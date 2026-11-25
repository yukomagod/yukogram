//go:build windows

package main

// Окно Yukogram: интерфейс открывается в своём окне (WebView2 — встроенный в Windows движок Edge),
// а не во вкладке браузера. Если WebView2 нет или он не запустился — открываем браузер, как раньше.
//
// Окно живёт в отдельном потоке со своей очередью сообщений. Крестик окно не закрывает, а прячет:
// Yukogram продолжает работать у часов, а следующее открытие — мгновенное.

import (
	"bytes"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"unsafe"

	webview2 "github.com/jchv/go-webview2"
	"github.com/jchv/go-webview2/webviewloader"
)

var (
	ole32                     = syscall.NewLazyDLL("ole32.dll")
	pCoInitializeEx           = ole32.NewProc("CoInitializeEx")
	pSetWindowLongPtrW        = user32.NewProc("SetWindowLongPtrW")
	pCallWindowProcW          = user32.NewProc("CallWindowProcW")
	pShowWindow               = user32.NewProc("ShowWindow")
	pIsIconic                 = user32.NewProc("IsIconic")
	pGetForegroundWindow      = user32.NewProc("GetForegroundWindow")
	pGetDpiForSystem          = user32.NewProc("GetDpiForSystem")
	pAllowSetForegroundWindow = user32.NewProc("AllowSetForegroundWindow")
	pFindWindowW              = user32.NewProc("FindWindowW")
	pSetWindowPos             = user32.NewProc("SetWindowPos")
	pSetDllDirectoryW         = kernel32.NewProc("SetDllDirectoryW")
	pRtlMoveMemory            = kernel32.NewProc("RtlMoveMemory")
)

const (
	coinitApartmentThreaded = 0x2
	gwlpWndProc             = ^uintptr(3) // -4
	wmClose                 = 0x0010
	wmShowUI                = wmApp + 20 // наше сообщение окну: показаться
	wmDpiChanged            = 0x02E0
	swpNoZOrder             = 0x0004
	swpNoActivate           = 0x0010
	swHide                  = 0
	swShow                  = 5
	swRestore               = 9
	smCxScreen              = 0
	smCyScreen              = 1
	asfwAny                 = ^uintptr(0) // ASFW_ANY = (DWORD)-1
)

const (
	winNone = iota
	winStarting
	winReady
	winFailed
)

type appWindow struct {
	base     string
	tray     *tray
	mu       sync.Mutex
	state    int
	wv       webview2.WebView
	hwnd     uintptr
	shown    bool
	chat     string // чат, который открыть по щелчку на уведомлении
	hinted   bool
	origProc uintptr
}

var (
	theWindow  *appWindow
	subProcPtr = syscall.NewCallback(windowSubProc)
)

func newAppWindow(base string, t *tray) *appWindow {
	theWindow = &appWindow{base: base, tray: t}
	return theWindow
}

// Open показывает окно с интерфейсом; если окно сделать нельзя — открывает браузер.
func (a *appWindow) Open(url string) {
	a.mu.Lock()
	state, hwnd := a.state, a.hwnd
	if state == winNone {
		a.state = winStarting
	}
	a.mu.Unlock()
	switch state {
	case winReady:
		pPostMessageW.Call(hwnd, wmShowUI, 0, 0)
	case winStarting:
		// окно вот-вот появится само
	case winFailed:
		openURL(url)
	default:
		go a.run(url)
	}
}

// OpenChat показывает окно и открывает в нём чат (по щелчку на уведомлении).
func (a *appWindow) OpenChat(url string) {
	a.mu.Lock()
	chat, ready := a.chat, a.state == winReady
	a.chat = ""
	a.mu.Unlock()
	a.Open(url)
	if ready && chat != "" {
		a.eval("window.dvOpenChat && window.dvOpenChat(" + jsQuote(chat) + ")")
	}
}

func (a *appWindow) eval(js string) {
	a.mu.Lock()
	wv := a.wv
	a.mu.Unlock()
	if wv != nil {
		wv.Dispatch(func() { wv.Eval(js) })
	}
}

func (a *appWindow) fail(url, why string) {
	a.mu.Lock()
	a.state = winFailed
	a.mu.Unlock()
	if why != "" {
		a.tray.balloon("Yukogram открылся в браузере", why, false)
	}
	openURL(url)
}

// prepareLoader кладёт WebView2Loader.dll в папку Yukogram и говорит Windows искать DLL там:
// так библиотека загружается обычным способом, а не из памяти.
func prepareLoader(dir string) {
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return
	}
	dll := filepath.Join(dir, "WebView2Loader.dll")
	if cur, err := os.ReadFile(dll); err != nil || !bytes.Equal(cur, webviewloader.WebView2Loader) {
		tmp := dll + ".tmp"
		if os.WriteFile(tmp, webviewloader.WebView2Loader, 0o644) == nil {
			if os.Rename(tmp, dll) != nil {
				_ = os.Remove(tmp)
			}
		}
	}
	pSetDllDirectoryW.Call(uintptr(unsafe.Pointer(utf16Ptr(dir))))
}

func windowSize() (int, int) {
	dpi := uintptr(96)
	if pGetDpiForSystem.Find() == nil {
		if d, _, _ := pGetDpiForSystem.Call(); d >= 96 {
			dpi = d
		}
	}
	w, h := int(1280*dpi/96), int(860*dpi/96)
	sw, _, _ := pGetSystemMetrics.Call(smCxScreen)
	sh, _, _ := pGetSystemMetrics.Call(smCyScreen)
	if sw > 0 && w > int(sw)-int(60*dpi/96) {
		w = int(sw) - int(60*dpi/96)
	}
	if sh > 0 && h > int(sh)-int(110*dpi/96) {
		h = int(sh) - int(110*dpi/96)
	}
	return w, h
}

func (a *appWindow) run(url string) {
	runtime.LockOSThread() // окно и его сообщения живут в этом потоке
	defer func() {
		if r := recover(); r != nil {
			a.fail(url, "Не получилось открыть окно Yukogram, поэтому он открыт в браузере.")
		}
	}()
	pCoInitializeEx.Call(0, coinitApartmentThreaded)

	webDir := filepath.Join(a.base, "webview")
	prepareLoader(webDir)
	if ver, err := webviewloader.GetInstalledVersion(); err != nil || ver == "" {
		a.fail(url, "В Windows нет компонента WebView2, поэтому Yukogram открыт в браузере. "+
			"Его можно поставить с сайта Microsoft: «WebView2 Runtime».")
		return
	}
	w, h := windowSize()
	wv := webview2.NewWithOptions(webview2.WebViewOptions{
		DataPath:  webDir,
		AutoFocus: true,
		WindowOptions: webview2.WindowOptions{
			Title: "Yukogram", Width: uint(w), Height: uint(h), IconId: 1, Center: true,
		},
	})
	if wv == nil {
		a.fail(url, "Не получилось открыть окно Yukogram, поэтому он открыт в браузере.")
		return
	}
	hwnd := uintptr(wv.Window())
	// Крестик прячет окно, а не закрывает его
	a.mu.Lock()
	a.hwnd = hwnd
	a.mu.Unlock()
	orig, _, _ := pSetWindowLongPtrW.Call(hwnd, gwlpWndProc, subProcPtr)
	a.mu.Lock()
	a.origProc = orig
	a.mu.Unlock()
	wv.SetSize(int(900*float64(w)/1280), int(600*float64(h)/860), webview2.HintMin)

	_ = wv.Bind("dvOpen", func(link string) {
		if strings.HasPrefix(link, "https://") || strings.HasPrefix(link, "http://") {
			openURL(link) // внешние ссылки — в обычном браузере
		}
	})
	_ = wv.Bind("dvNotify", func(title, body, chat string) {
		if a.windowVisible() {
			return // окно и так перед глазами
		}
		a.mu.Lock()
		a.chat = chat
		a.mu.Unlock()
		a.tray.balloon(title, body, false)
	})
	wv.Init("window.dvNative = true; window.dvShown = true;")
	wv.Navigate(url)

	a.mu.Lock()
	a.wv, a.state, a.shown = wv, winReady, true
	a.mu.Unlock()
	pSetForegroundWindow.Call(hwnd)

	wv.Run() // до выхода из программы

	a.mu.Lock()
	a.wv, a.hwnd, a.state, a.shown = nil, 0, winNone, false
	a.mu.Unlock()
}

// windowSubProc перехватывает сообщения окна до библиотеки WebView2.
func windowSubProc(hwnd, msg, wparam, lparam uintptr) uintptr {
	a := theWindow
	if a == nil {
		return 0
	}
	switch uint32(msg) {
	case wmClose:
		pShowWindow.Call(hwnd, swHide)
		a.mu.Lock()
		a.shown = false
		first := !a.hinted
		a.hinted = true
		wv := a.wv
		a.mu.Unlock()
		if wv != nil {
			wv.Eval("window.dvShown = false")
		}
		if first {
			marker := filepath.Join(a.base, "data", ".window-hint")
			if !fileExists(marker) {
				a.tray.balloon("Yukogram работает дальше",
					"Окно закрыто, но Yukogram отвечает. Он здесь, у часов: щелчок — открыть, правая кнопка — выключить.", false)
				_ = os.WriteFile(marker, []byte("1"), 0o644)
			}
		}
		return 0
	case wmDpiChanged:
		// окно перетащили на экран с другим масштабом — берём размер, который предлагает Windows
		var r struct{ Left, Top, Right, Bottom int32 }
		pRtlMoveMemory.Call(uintptr(unsafe.Pointer(&r)), lparam, unsafe.Sizeof(r))
		pSetWindowPos.Call(hwnd, 0, uintptr(r.Left), uintptr(r.Top), uintptr(r.Right-r.Left), uintptr(r.Bottom-r.Top),
			swpNoZOrder|swpNoActivate)
		return 0
	case wmShowUI:
		if r, _, _ := pIsIconic.Call(hwnd); r != 0 {
			pShowWindow.Call(hwnd, swRestore)
		} else {
			pShowWindow.Call(hwnd, swShow)
		}
		pSetForegroundWindow.Call(hwnd)
		a.mu.Lock()
		a.shown = true
		wv := a.wv
		a.mu.Unlock()
		if wv != nil {
			wv.Eval("window.dvShown = true")
		}
		return 0
	}
	a.mu.Lock()
	orig := a.origProc
	a.mu.Unlock()
	if orig == 0 {
		r, _, _ := pDefWindowProcW.Call(hwnd, msg, wparam, lparam)
		return r
	}
	r, _, _ := pCallWindowProcW.Call(orig, hwnd, msg, wparam, lparam)
	return r
}

// windowVisible — окно на экране и в фокусе (тогда уведомления не нужны).
func (a *appWindow) windowVisible() bool {
	a.mu.Lock()
	defer a.mu.Unlock()
	if a.state != winReady || !a.shown {
		return false
	}
	fg, _, _ := pGetForegroundWindow.Call()
	return fg == a.hwnd
}

// signalRunning просит уже запущенного Yukogram показать своё окно. false — не нашли его.
func signalRunning() bool {
	h, _, _ := pFindWindowW.Call(uintptr(unsafe.Pointer(utf16Ptr("YukogramTrayWindow"))), 0)
	if h == 0 || registerShowMessage() == 0 {
		return false
	}
	pAllowSetForegroundWindow.Call(asfwAny) // разрешаем ему вывести окно на передний план
	r, _, _ := pPostMessageW.Call(h, uintptr(showMessage), 0, 0)
	return r != 0
}

func jsQuote(s string) string {
	var b strings.Builder
	b.WriteByte('"')
	for _, r := range s {
		switch {
		case r == '"' || r == '\\':
			b.WriteByte('\\')
			b.WriteRune(r)
		case r < 0x20 || r == 0x2028 || r == 0x2029:
			b.WriteString(`\u`)
			const hex = "0123456789abcdef"
			b.WriteByte(hex[(r>>12)&0xF])
			b.WriteByte(hex[(r>>8)&0xF])
			b.WriteByte(hex[(r>>4)&0xF])
			b.WriteByte(hex[r&0xF])
		default:
			b.WriteRune(r)
		}
	}
	b.WriteByte('"')
	return b.String()
}

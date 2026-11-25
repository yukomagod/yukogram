//go:build windows

package main

// Минимальные обёртки над Win32 API: окно-невидимка для трея, значок, меню, окна сообщений.

import (
	"os/exec"
	"strings"
	"syscall"
	"time"
	"unicode/utf16"
	"unsafe"
)

var (
	user32   = syscall.NewLazyDLL("user32.dll")
	shell32  = syscall.NewLazyDLL("shell32.dll")
	kernel32 = syscall.NewLazyDLL("kernel32.dll")

	pMessageBoxW            = user32.NewProc("MessageBoxW")
	pRegisterClassExW       = user32.NewProc("RegisterClassExW")
	pCreateWindowExW        = user32.NewProc("CreateWindowExW")
	pDefWindowProcW         = user32.NewProc("DefWindowProcW")
	pDestroyWindow          = user32.NewProc("DestroyWindow")
	pGetMessageW            = user32.NewProc("GetMessageW")
	pTranslateMessage       = user32.NewProc("TranslateMessage")
	pDispatchMessageW       = user32.NewProc("DispatchMessageW")
	pPostQuitMessage        = user32.NewProc("PostQuitMessage")
	pPostMessageW           = user32.NewProc("PostMessageW")
	pCreatePopupMenu        = user32.NewProc("CreatePopupMenu")
	pAppendMenuW            = user32.NewProc("AppendMenuW")
	pSetMenuDefaultItem     = user32.NewProc("SetMenuDefaultItem")
	pTrackPopupMenu         = user32.NewProc("TrackPopupMenu")
	pDestroyMenu            = user32.NewProc("DestroyMenu")
	pSetForegroundWindow    = user32.NewProc("SetForegroundWindow")
	pGetCursorPos           = user32.NewProc("GetCursorPos")
	pLoadImageW             = user32.NewProc("LoadImageW")
	pGetSystemMetrics       = user32.NewProc("GetSystemMetrics")
	pRegisterWindowMessageW = user32.NewProc("RegisterWindowMessageW")
	pShellNotifyIconW       = shell32.NewProc("Shell_NotifyIconW")
	pShellExecuteW          = shell32.NewProc("ShellExecuteW")
	pGetModuleHandleW       = kernel32.NewProc("GetModuleHandleW")
	pCreateMutexW           = kernel32.NewProc("CreateMutexW")
	pCloseHandle            = kernel32.NewProc("CloseHandle")
	pOpenProcess            = kernel32.NewProc("OpenProcess")
	pGetExitCodeProcess     = kernel32.NewProc("GetExitCodeProcess")
)

const (
	wmNull          = 0x0000
	wmDestroy       = 0x0002
	wmContextMenu   = 0x007B
	wmLButtonUp     = 0x0202
	wmRButtonUp     = 0x0205
	wmApp           = 0x8000
	nimAdd          = 0
	nimModify       = 1
	nimDelete       = 2
	nifMessage      = 0x01
	nifIcon         = 0x02
	nifTip          = 0x04
	nifInfo         = 0x10
	niifInfo        = 0x01
	niifWarning     = 0x02
	mfString        = 0x0000
	mfSeparator     = 0x0800
	tpmRightButton  = 0x0002
	tpmNoNotify     = 0x0080
	tpmReturnCmd    = 0x0100
	imageIcon       = 1
	smCxSmIcon      = 49
	smCySmIcon      = 50
	mbOK            = 0x00000000
	mbYesNo         = 0x00000004
	mbIconQuestion  = 0x00000020
	idYes           = 6
	processQueryLtd = 0x1000
	stillActive     = 259
	mbIconError     = 0x00000010
	mbIconInfo      = 0x00000040
	mbSetForeground = 0x00010000
	mbTopMost       = 0x00040000
	swShowNormal    = 1
	errAlreadyExist = 183
	createNoWindow  = 0x08000000
)

type point struct{ X, Y int32 }

type winMsg struct {
	Hwnd     uintptr
	Message  uint32
	WParam   uintptr
	LParam   uintptr
	Time     uint32
	Pt       point
	LPrivate uint32
}

type wndClassExW struct {
	Size       uint32
	Style      uint32
	WndProc    uintptr
	ClsExtra   int32
	WndExtra   int32
	Instance   uintptr
	Icon       uintptr
	Cursor     uintptr
	Background uintptr
	MenuName   *uint16
	ClassName  *uint16
	IconSm     uintptr
}

// NOTIFYICONDATAW (Windows Vista и новее), 976 байт на x64.
type notifyIconDataW struct {
	Size            uint32
	Wnd             uintptr
	ID              uint32
	Flags           uint32
	CallbackMessage uint32
	Icon            uintptr
	Tip             [128]uint16
	State           uint32
	StateMask       uint32
	Info            [256]uint16
	TimeoutVersion  uint32
	InfoTitle       [64]uint16
	InfoFlags       uint32
	GuidItem        [16]byte
	BalloonIcon     uintptr
}

func utf16Ptr(s string) *uint16 {
	p, err := syscall.UTF16PtrFromString(s)
	if err != nil { // в строке нулевой символ — убираем его
		p, _ = syscall.UTF16PtrFromString(strings.ReplaceAll(s, "\x00", ""))
	}
	return p
}

// copyUTF16 кладёт строку в массив фиксированной длины с нулём на конце.
func copyUTF16(dst []uint16, s string) {
	enc := utf16.Encode([]rune(s))
	if len(enc) > len(dst)-1 {
		enc = enc[:len(dst)-1]
	}
	n := copy(dst, enc)
	for i := n; i < len(dst); i++ {
		dst[i] = 0
	}
}

func msgBox(text string, isError bool) {
	icon := uintptr(mbIconInfo)
	if isError {
		icon = mbIconError
	}
	pMessageBoxW.Call(0, uintptr(unsafe.Pointer(utf16Ptr(text))), uintptr(unsafe.Pointer(utf16Ptr("Yukogram"))),
		mbOK|icon|mbSetForeground|mbTopMost)
}

// askYesNo задаёт вопрос «Да / Нет».
func askYesNo(text string) bool {
	r, _, _ := pMessageBoxW.Call(0, uintptr(unsafe.Pointer(utf16Ptr(text))), uintptr(unsafe.Pointer(utf16Ptr("Yukogram"))),
		mbYesNo|mbIconQuestion|mbSetForeground|mbTopMost)
	return r == idYes
}

// processAlive — жив ли процесс с таким номером.
func processAlive(pid int) bool {
	if pid <= 0 {
		return false
	}
	h, _, _ := pOpenProcess.Call(processQueryLtd, 0, uintptr(pid))
	if h == 0 {
		return false
	}
	defer pCloseHandle.Call(h)
	var code uint32
	r, _, _ := pGetExitCodeProcess.Call(h, uintptr(unsafe.Pointer(&code)))
	return r != 0 && code == stillActive
}

// openURL открывает адрес в браузере по умолчанию.
func openURL(url string) {
	cmd := exec.Command("rundll32.exe", "url.dll,FileProtocolHandler", url)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
	if cmd.Start() == nil {
		go cmd.Wait()
		return
	}
	pShellExecuteW.Call(0, uintptr(unsafe.Pointer(utf16Ptr("open"))), uintptr(unsafe.Pointer(utf16Ptr(url))),
		0, 0, swShowNormal)
}

var instanceMutex uintptr

// singleInstance возвращает false, если Yukogram уже запущен (любая версия — имя у всех одно).
func singleInstance() bool {
	h, _, err := pCreateMutexW.Call(0, 0, uintptr(unsafe.Pointer(utf16Ptr(`Local\YukogramTrayApp`))))
	instanceMutex = h
	if errno, ok := err.(syscall.Errno); ok && errno == errAlreadyExist {
		return false
	}
	return true
}

// waitInstanceFree ждёт, пока закроется другой Yukogram, и занимает его место.
func waitInstanceFree(timeout time.Duration) bool {
	deadline := time.Now().Add(timeout)
	for {
		if instanceMutex != 0 {
			pCloseHandle.Call(instanceMutex) // наш дескриптор тоже держит мьютекс — отпускаем
			instanceMutex = 0
		}
		if singleInstance() {
			return true
		}
		if time.Now().After(deadline) {
			return false
		}
		time.Sleep(500 * time.Millisecond)
	}
}

//go:build windows

package main

// Значок Yukogram в трее (у часов): щелчок — открыть, правая кнопка — меню.

import (
	"fmt"
	"sync"
	"syscall"
	"time"
	"unsafe"
)

const (
	trayCallback = wmApp + 1
	trayUpdate   = wmApp + 2
	trayClose    = wmApp + 3

	menuOpen    = 1
	menuPause   = 2
	menuQuit    = 3
	menuBrowser = 4

	ninBalloonUserClick = 0x0405 // щелчок по всплывающему уведомлению
)

// showMessage — общее для всех копий Yukogram сообщение «покажи окно»
// (его шлёт повторно запущенный Yukogram.exe).
var showMessage uint32

func registerShowMessage() uint32 {
	if showMessage == 0 {
		r, _, _ := pRegisterWindowMessageW.Call(uintptr(unsafe.Pointer(utf16Ptr("YukogramShowWindow"))))
		showMessage = uint32(r)
	}
	return showMessage
}

type tray struct {
	hwnd           uintptr
	icon           uintptr
	nid            notifyIconDataW
	taskbarCreated uint32
	lastClick      time.Time

	mu           sync.Mutex
	tip          string
	balloonTitle string
	balloonText  string
	balloonWarn  bool
	balloonDue   bool

	onOpen    func()
	onQuit    func()
	onPause   func(paused bool)
	onBrowser func()
	onBalloon func()
	paused    func() (paused bool, known bool)
}

var (
	theTray   *tray
	trayClass wndClassExW
	trayProc  = syscall.NewCallback(trayWndProc)
)

func newTray(tip string) (*tray, error) {
	t := &tray{tip: tip}
	theTray = t
	hinst, _, _ := pGetModuleHandleW.Call(0)
	trayClass = wndClassExW{WndProc: trayProc, Instance: hinst, ClassName: utf16Ptr("YukogramTrayWindow")}
	trayClass.Size = uint32(unsafe.Sizeof(trayClass))
	if r, _, err := pRegisterClassExW.Call(uintptr(unsafe.Pointer(&trayClass))); r == 0 {
		return nil, fmt.Errorf("RegisterClassEx: %v", err)
	}
	hwnd, _, err := pCreateWindowExW.Call(0, uintptr(unsafe.Pointer(trayClass.ClassName)),
		uintptr(unsafe.Pointer(utf16Ptr("Yukogram"))), 0, 0, 0, 0, 0, 0, 0, hinst, 0)
	if hwnd == 0 {
		return nil, fmt.Errorf("CreateWindowEx: %v", err)
	}
	t.hwnd = hwnd
	r, _, _ := pRegisterWindowMessageW.Call(uintptr(unsafe.Pointer(utf16Ptr("TaskbarCreated"))))
	t.taskbarCreated = uint32(r)
	registerShowMessage()
	cx, _, _ := pGetSystemMetrics.Call(smCxSmIcon)
	cy, _, _ := pGetSystemMetrics.Call(smCySmIcon)
	t.icon, _, _ = pLoadImageW.Call(hinst, 1, imageIcon, cx, cy, 0) // значок №1 из ресурсов exe
	t.add()
	return t, nil
}

func (t *tray) add() {
	t.mu.Lock()
	tip := t.tip
	t.mu.Unlock()
	t.nid = notifyIconDataW{}
	t.nid.Size = uint32(unsafe.Sizeof(t.nid))
	t.nid.Wnd = t.hwnd
	t.nid.ID = 1
	t.nid.Flags = nifMessage | nifIcon | nifTip
	t.nid.CallbackMessage = trayCallback
	t.nid.Icon = t.icon
	copyUTF16(t.nid.Tip[:], tip)
	pShellNotifyIconW.Call(nimAdd, uintptr(unsafe.Pointer(&t.nid)))
}

// apply выполняется в потоке окна: обновляет подсказку и показывает всплывающее уведомление.
func (t *tray) apply() {
	t.mu.Lock()
	tip, title, text, warn, due := t.tip, t.balloonTitle, t.balloonText, t.balloonWarn, t.balloonDue
	t.balloonDue = false
	t.mu.Unlock()
	t.nid.Flags = nifTip
	copyUTF16(t.nid.Tip[:], tip)
	if due {
		t.nid.Flags |= nifInfo
		copyUTF16(t.nid.InfoTitle[:], title)
		copyUTF16(t.nid.Info[:], text)
		t.nid.InfoFlags = niifInfo
		if warn {
			t.nid.InfoFlags = niifWarning
		}
	}
	pShellNotifyIconW.Call(nimModify, uintptr(unsafe.Pointer(&t.nid)))
}

func (t *tray) remove() {
	t.nid.Flags = 0
	pShellNotifyIconW.Call(nimDelete, uintptr(unsafe.Pointer(&t.nid)))
}

// Эти три метода можно вызывать из любой горутины.

func (t *tray) setTip(tip string) {
	t.mu.Lock()
	t.tip = tip
	t.mu.Unlock()
	pPostMessageW.Call(t.hwnd, trayUpdate, 0, 0)
}

func (t *tray) balloon(title, text string, warn bool) {
	t.mu.Lock()
	t.balloonTitle, t.balloonText, t.balloonWarn, t.balloonDue = title, text, warn, true
	t.mu.Unlock()
	pPostMessageW.Call(t.hwnd, trayUpdate, 0, 0)
}

func (t *tray) close() {
	pPostMessageW.Call(t.hwnd, trayClose, 0, 0)
}

func (t *tray) loop() {
	var m winMsg
	for {
		r, _, _ := pGetMessageW.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(r) <= 0 { // WM_QUIT или ошибка
			return
		}
		pTranslateMessage.Call(uintptr(unsafe.Pointer(&m)))
		pDispatchMessageW.Call(uintptr(unsafe.Pointer(&m)))
	}
}

func appendMenu(menu uintptr, flags uint32, id uintptr, text string) {
	var p *uint16
	if text != "" {
		p = utf16Ptr(text)
	}
	pAppendMenuW.Call(menu, uintptr(flags), id, uintptr(unsafe.Pointer(p)))
}

func (t *tray) showMenu() {
	paused, known := false, false
	if t.paused != nil {
		paused, known = t.paused()
	}
	menu, _, _ := pCreatePopupMenu.Call()
	if menu == 0 {
		return
	}
	defer pDestroyMenu.Call(menu)
	appendMenu(menu, mfString, menuOpen, "Открыть Yukogram")
	appendMenu(menu, mfString, menuBrowser, "Открыть в браузере")
	if known {
		label := "Поставить авто-ответы на паузу"
		if paused {
			label = "Включить авто-ответы"
		}
		appendMenu(menu, mfString, menuPause, label)
	}
	appendMenu(menu, mfSeparator, 0, "")
	appendMenu(menu, mfString, menuQuit, "Выключить Yukogram")
	pSetMenuDefaultItem.Call(menu, menuOpen, 0)
	var pt point
	pGetCursorPos.Call(uintptr(unsafe.Pointer(&pt)))
	pSetForegroundWindow.Call(t.hwnd)
	cmd, _, _ := pTrackPopupMenu.Call(menu, tpmRightButton|tpmReturnCmd|tpmNoNotify,
		uintptr(pt.X), uintptr(pt.Y), 0, t.hwnd, 0)
	pPostMessageW.Call(t.hwnd, wmNull, 0, 0)
	switch cmd {
	case menuOpen:
		if t.onOpen != nil {
			go t.onOpen()
		}
	case menuPause:
		if t.onPause != nil {
			go t.onPause(!paused)
		}
	case menuQuit:
		if t.onQuit != nil {
			go t.onQuit()
		}
	case menuBrowser:
		if t.onBrowser != nil {
			go t.onBrowser()
		}
	}
}

func trayWndProc(hwnd, msg, wparam, lparam uintptr) uintptr {
	t := theTray
	switch uint32(msg) {
	case trayCallback:
		if t != nil {
			switch uint32(lparam) & 0xFFFF {
			case wmLButtonUp:
				if t.onOpen != nil && time.Since(t.lastClick) > time.Second {
					t.lastClick = time.Now()
					go t.onOpen()
				}
			case wmRButtonUp, wmContextMenu:
				t.showMenu()
			case ninBalloonUserClick:
				if t.onBalloon != nil {
					go t.onBalloon()
				} else if t.onOpen != nil {
					go t.onOpen()
				}
			}
		}
		return 0
	case trayUpdate:
		if t != nil {
			t.apply()
		}
		return 0
	case trayClose:
		pDestroyWindow.Call(hwnd)
		return 0
	case wmDestroy:
		if t != nil {
			t.remove()
		}
		pPostQuitMessage.Call(0)
		return 0
	}
	if t != nil && showMessage != 0 && uint32(msg) == showMessage {
		if t.onOpen != nil {
			go t.onOpen() // повторный запуск Yukogram.exe — показываем окно
		}
		return 0
	}
	if t != nil && t.taskbarCreated != 0 && uint32(msg) == t.taskbarCreated {
		t.add() // Проводник перезапустился — возвращаем значок
		return 0
	}
	r, _, _ := pDefWindowProcW.Call(hwnd, msg, wparam, lparam)
	return r
}

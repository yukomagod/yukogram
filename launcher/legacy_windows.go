//go:build windows

package main

import (
	"bytes"
	"io"
	"net/http"
	"regexp"
	"strings"
	"time"
	"unsafe"
)

var pOpenMutexW = kernel32.NewProc("OpenMutexW")

const synchronizeAccess = 0x00100000

// legacyRunning — работает ли ещё «Двойник» (старое имя Yukogram): его значок у часов или сам Python без значка.
func legacyRunning(old string) bool {
	if h, _, _ := pOpenMutexW.Call(synchronizeAccess, 0, uintptr(unsafe.Pointer(utf16Ptr(`Local\DvoinikTrayApp`)))); h != 0 {
		pCloseHandle.Call(h)
		return true
	}
	resp, err := (&http.Client{Timeout: 1500 * time.Millisecond}).Get(currentURL(old) + "/ping")
	if err != nil {
		return false
	}
	defer resp.Body.Close()
	b, _ := io.ReadAll(io.LimitReader(resp.Body, 200))
	return strings.HasPrefix(strings.TrimSpace(string(b)), "dvoinik")
}

// closeLegacy закрывает работающий «Двойник» (спросив), чтобы перенести его данные.
// false — запускаться не надо (отказались или он не закрылся).
func closeLegacy(old string) bool {
	if !legacyRunning(old) {
		return true
	}
	if !askYesNo("Сейчас работает «Двойник» — так раньше назывался Yukogram.\n\n" +
		"Закрыть его и запустить Yukogram? Стиль, настройки и вход в Telegram переедут сами.") {
		return false
	}
	quitLegacy(old)
	deadline := time.Now().Add(45 * time.Second)
	for time.Now().Before(deadline) {
		if !legacyRunning(old) {
			time.Sleep(2 * time.Second) // пусть его окно и Python отпустят файлы
			return true
		}
		time.Sleep(500 * time.Millisecond)
	}
	msgBox("«Двойник» не закрылся. Закрой его через значок у часов (правая кнопка → «Выключить Двойника») "+
		"и запусти Yukogram снова.", true)
	return false
}

var tokenRe = regexp.MustCompile(`DV_TOKEN = "([^"]+)"`)

// quitLegacy просит «Двойник» выключиться: через его значок у часов (секрет из control.json), а если Python
// работает без значка — так же, как кнопка «Выключить» в его окне.
func quitLegacy(old string) {
	if info, ok := readControl(old); ok && processAlive(info.PID) {
		other := &host{base: old, secret: info.Secret}
		if _, err := other.call(http.MethodPost, "quit", nil, 5*time.Second); err == nil {
			return
		}
	}
	url := currentURL(old)
	client := &http.Client{Timeout: 5 * time.Second}
	resp, err := client.Get(url + "/")
	if err != nil {
		return
	}
	page, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	resp.Body.Close()
	m := tokenRe.FindSubmatch(page)
	if m == nil {
		return
	}
	req, err := http.NewRequest(http.MethodPost, url+"/api/quit", bytes.NewReader([]byte("{}")))
	if err != nil {
		return
	}
	req.Header.Set("X-Token", string(m[1]))
	req.Header.Set("Content-Type", "application/json")
	if r, err := client.Do(req); err == nil {
		r.Body.Close()
	}
}

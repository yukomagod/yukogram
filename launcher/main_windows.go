//go:build windows

package main

// Yukogram.exe: запускает Yukogram без чёрного окна и держит значок в трее.
// Сам Yukogram — это Python-программа в папке app. Python и данные лежат в общей папке
// %LOCALAPPDATA%\Yukogram — их видит любая версия, поэтому стиль переезжает в новую версию сам.

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"time"
)

func init() {
	runtime.LockOSThread() // окно трея и его очередь сообщений живут в главном потоке
}

func main() {
	exe, err := os.Executable()
	if err != nil {
		msgBox("Не могу понять, где лежит программа: "+err.Error(), true)
		return
	}
	exeDir := filepath.Dir(exe)
	// Флаги самого Yukogram.exe (Python о них не знает):
	//   --tray     — запуститься без окна, только значком у часов (удобно для автозапуска)
	//   --browser  — открывать интерфейс в браузере, а не в своём окне
	trayOnly, browserOnly := false, false
	var pyArgs []string
	for _, a := range os.Args[1:] {
		switch strings.ToLower(strings.TrimLeft(a, "-/")) {
		case "tray":
			trayOnly = true
		case "browser":
			browserOnly = true
		default:
			pyArgs = append(pyArgs, a)
		}
	}
	if !fileExists(filepath.Join(exeDir, "app", "main.py")) {
		msgBox("Рядом с Yukogram.exe должна лежать папка app.\n\nРаспакуй архив целиком и запускай Yukogram.exe из распакованной папки.", true)
		return
	}
	base := sharedBase(os.Getenv("LOCALAPPDATA"), exeDir)
	if !singleInstance() && !takeOver(base) {
		return
	}
	// Раньше Yukogram назывался «Двойник» и жил в %LOCALAPPDATA%\Dvoinik — забираем оттуда стиль, настройки и вход
	if old := legacyBase(os.Getenv("LOCALAPPDATA")); old != "" && old != base && dirExists(old) {
		if !closeLegacy(old) {
			return
		}
		base = migrateBase(old, base, 20)
	}
	if err := os.MkdirAll(filepath.Join(base, "data"), 0o755); err != nil {
		base = exeDir // общую папку создать не вышло — работаем рядом с программой, как раньше
	}
	t, err := newTray("Yukogram — запускается…")
	if err != nil {
		msgBox("Не получилось создать значок в трее: "+err.Error(), true)
		return
	}
	h := &host{base: base, exe: exe, exeDir: exeDir, tray: t, pyArgs: pyArgs, trayOnly: trayOnly, browserOnly: browserOnly}
	h.win = newAppWindow(base, t)
	t.onOpen = h.openUI
	t.onBrowser = func() {
		if h.waitReady(60 * time.Second) {
			openURL(currentURL(base))
		}
	}
	t.onBalloon = func() {
		if !h.waitReady(10 * time.Second) {
			return
		}
		if h.browserOnly {
			openURL(currentURL(base))
			return
		}
		h.win.OpenChat(currentURL(base))
	}
	t.onQuit = h.quit
	t.onPause = h.setPaused
	t.paused = h.pausedState
	go h.run()
	t.loop()
}

// takeOver решает, что делать, если Yukogram уже запущен. true — можно запускаться дальше.
func takeOver(base string) bool {
	info, ok := readControl(base)
	for i := 0; i < 8 && !ok; i++ { // если Yukogram запустили дважды подряд, первый ещё может записывать control.json
		time.Sleep(250 * time.Millisecond)
		info, ok = readControl(base)
	}
	if ok && !processAlive(info.PID) {
		ok = false // control.json остался от Yukogram, который уже не работает
	}
	if !ok {
		// Версии до 1.4 не оставляют control.json — закрыть их отсюда нельзя
		msgBox("Сейчас работает старая версия Yukogram.\n\nВыключи её: правой кнопкой по значку у часов (буква Y на тёмном круге) → «Выключить Yukogram». "+
			"Потом запусти эту версию снова — стиль, настройки и вход в Telegram перенесутся сами.", false)
		return false
	}
	switch compareVersions(info.Version, appVersion) {
	case 0:
		showRunning(base) // уже работает эта же версия — просто показываем её окно
		return false
	case 1:
		msgBox(fmt.Sprintf("Сейчас работает более новая версия Yukogram (%s) — открываю её.\n\nЭту копию (%s) можно удалить.", info.Version, appVersion), false)
		showRunning(base)
		return false
	}
	q := fmt.Sprintf("Сейчас работает Yukogram %s.\n\nЗакрыть его и запустить версию %s? Стиль, настройки и вход в Telegram общие — ничего не потеряется.", info.Version, appVersion)
	if !askYesNo(q) {
		openURL(currentURL(base))
		return false
	}
	other := &host{base: base, secret: info.Secret}
	if _, err := other.call(http.MethodPost, "quit", nil, 5*time.Second); err != nil {
		msgBox("Не получилось закрыть работающую версию: "+err.Error()+"\n\nЗакрой её через значок у часов (правая кнопка → «Выключить Yukogram») и запусти эту версию снова.", true)
		return false
	}
	if waitInstanceFree(40 * time.Second) {
		return true
	}
	msgBox("Работающая версия Yukogram не закрылась. Закрой её через значок у часов и запусти эту версию снова.", true)
	return false
}

// showRunning показывает окно уже работающего Yukogram (версии 1.7 и новее), а если не вышло — браузер.
func showRunning(base string) {
	if !signalRunning() {
		openURL(currentURL(base))
	}
}

type host struct {
	base        string
	exe         string // путь к Yukogram.exe — для автозапуска вместе с Windows
	exeDir      string
	pyArgs      []string
	trayOnly    bool
	browserOnly bool
	win         *appWindow
	tray        *tray
	secret      string
	mu          sync.Mutex
	cmd         *exec.Cmd
	exited      bool
	closing     bool
}

func randomHex(n int) string {
	b := make([]byte, n)
	if _, err := rand.Read(b); err != nil {
		return fmt.Sprint(time.Now().UnixNano())
	}
	return hex.EncodeToString(b)
}

func (h *host) run() {
	defer h.tray.close()
	data := filepath.Join(h.base, "data")
	if err := os.MkdirAll(data, 0o755); err != nil {
		msgBox("Не могу создать папку для данных Yukogram:\n"+data+"\n\n"+err.Error(), true)
		return
	}
	_ = os.Remove(filepath.Join(data, "server.json")) // адрес от прошлого запуска уже не нужен
	h.secret = randomHex(16)
	_ = writeControl(h.base, controlInfo{Secret: h.secret, Version: appVersion, PID: os.Getpid()})
	defer removeControl(h.base, h.secret)
	py, err := h.python()
	if err != nil {
		msgBox(err.Error(), true)
		return
	}
	logPath := filepath.Join(data, "console.log")
	logf, err := os.Create(logPath)
	if err != nil {
		msgBox("Не могу записать журнал в папку data: "+err.Error(), true)
		return
	}
	defer logf.Close()
	// Браузер Python не открывает: интерфейс показывает Yukogram.exe в своём окне
	args := append([]string{"-X", "utf8", filepath.Join(h.exeDir, "app", "main.py"), "--launcher", "--no-browser"}, h.pyArgs...)
	cmd := exec.Command(py, args...)
	cmd.Dir = filepath.Join(h.exeDir, "app")
	cmd.Env = append(cleanEnv(os.Environ()),
		"YUKOGRAM_DATA="+data, "YUKOGRAM_CONTROL="+h.secret, "YUKOGRAM_EXE="+h.exe, "PYTHONUTF8=1", "PYTHONIOENCODING=utf-8")
	cmd.Stdout, cmd.Stderr = logf, logf
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: createNoWindow}
	if err := cmd.Start(); err != nil {
		msgBox("Не получилось запустить Yukogram: "+err.Error(), true)
		return
	}
	h.mu.Lock()
	h.cmd = cmd
	h.mu.Unlock()
	h.tray.setTip("Yukogram работает")
	go h.afterStart()

	err = cmd.Wait()
	h.mu.Lock()
	h.exited = true
	closing := h.closing
	h.mu.Unlock()
	if err != nil && !closing {
		msg := "Yukogram неожиданно остановился."
		if t := tail(logPath, 14); t != "" {
			msg += "\n\nПоследние строки журнала:\n" + t
		}
		msg += "\n\nПолный журнал: " + logPath
		msgBox(msg, true)
	}
}

// python возвращает путь к python.exe: из общей папки (или рядом с программой, как было до 1.4),
// а при самом первом запуске скачивает его.
func (h *host) python() (string, error) {
	if py, ok := pickRuntime(h.base, h.exeDir); ok {
		return py, nil
	}
	h.tray.setTip("Yukogram: первый запуск — скачиваю Python…")
	h.tray.balloon("Первый запуск", "Скачиваю Python (около 10 МБ) — это займёт минуту. Потом Yukogram откроется сам.", false)
	last := -1
	py, err := ensureRuntime(h.base, func(v string, done, total int64) {
		if total <= 0 {
			return
		}
		pct := int(done * 100 / total)
		if pct/5 != last/5 {
			last = pct
			h.tray.setTip(fmt.Sprintf("Yukogram: скачиваю Python %s — %d%%", v, pct))
		}
	})
	if err == nil {
		return py, nil
	}
	if sys := systemPython(); sys != "" { // запасной вариант — Python, уже установленный на компьютере
		return sys, nil
	}
	return "", fmt.Errorf("Не получилось скачать Python с python.org:\n%v\n\nПроверь интернет и запусти Yukogram ещё раз. "+
		"Если не поможет — установи Python 3.11 или новее с python.org, Yukogram возьмёт его.", err)
}

// systemPython ищет установленный Python 3.11+ через лаунчер py.exe.
func systemPython() string {
	cmd := exec.Command("py", "-3", "-c",
		"import sys; print(sys.executable) if sys.version_info >= (3, 11) else sys.exit(1)")
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: createNoWindow}
	out, err := cmd.Output()
	if err != nil {
		return ""
	}
	p := strings.TrimSpace(string(out))
	if strings.HasSuffix(strings.ToLower(p), "pythonw.exe") {
		p = p[:len(p)-len("pythonw.exe")] + "python.exe"
	}
	if fileExists(p) {
		return p
	}
	return ""
}

// afterStart ждёт, пока Yukogram запустится, открывает окно и один раз подсказывает, где он живёт.
func (h *host) afterStart() {
	if !h.waitReady(3 * time.Minute) {
		return
	}
	if !h.trayOnly {
		h.openUI()
	}
	marker := filepath.Join(h.base, "data", ".tray-hint")
	if !fileExists(marker) {
		h.tray.balloon("Yukogram работает", "Он здесь, у часов. Щелчок — открыть, правая кнопка — пауза и выключение.", false)
		_ = os.WriteFile(marker, []byte("1"), 0o644)
	}
}

// waitReady ждёт, пока Python-часть запишет свой адрес (data/server.json).
func (h *host) waitReady(timeout time.Duration) bool {
	deadline := time.Now().Add(timeout)
	for {
		if fileExists(filepath.Join(h.base, "data", "server.json")) {
			return true
		}
		h.mu.Lock()
		dead := h.exited
		h.mu.Unlock()
		if dead || time.Now().After(deadline) {
			return false
		}
		time.Sleep(300 * time.Millisecond)
	}
}

// openUI открывает интерфейс: в своём окне, а если так нельзя или попросили — в браузере.
func (h *host) openUI() {
	if !h.waitReady(60 * time.Second) {
		h.tray.balloon("Yukogram ещё запускается", "Подожди немного — он откроется сам.", false)
		return
	}
	url := currentURL(h.base)
	if h.browserOnly {
		openURL(url)
		return
	}
	h.win.Open(url)
}

func (h *host) call(method, action string, body any, timeout time.Duration) (map[string]any, error) {
	var rd io.Reader
	if body != nil {
		b, _ := json.Marshal(body)
		rd = bytes.NewReader(b)
	}
	req, err := http.NewRequest(method, currentURL(h.base)+"/api/control/"+action, rd)
	if err != nil {
		return nil, err
	}
	req.Header.Set("X-Control", h.secret)
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	resp, err := (&http.Client{Timeout: timeout}).Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("ответ %s", resp.Status)
	}
	var out map[string]any
	err = json.NewDecoder(resp.Body).Decode(&out)
	return out, err
}

func (h *host) pausedState() (bool, bool) {
	h.mu.Lock()
	running := h.cmd != nil && !h.exited
	h.mu.Unlock()
	if !running {
		return false, false
	}
	out, err := h.call(http.MethodGet, "state", nil, 700*time.Millisecond)
	if err != nil {
		return false, false
	}
	p, ok := out["paused"].(bool)
	return p, ok
}

func (h *host) setPaused(paused bool) {
	if _, err := h.call(http.MethodPost, "pause", map[string]bool{"paused": paused}, 3*time.Second); err != nil {
		h.tray.balloon("Yukogram", "Не получилось: "+err.Error(), true)
		return
	}
	if paused {
		h.tray.balloon("Авто-ответы на паузе", "Yukogram не отвечает сам ни в одном чате. Подсказки работают.", false)
	} else {
		h.tray.balloon("Авто-ответы включены", "В чатах с режимом «Авто» Yukogram снова отвечает сам.", false)
	}
}

// quit аккуратно выключает Yukogram, а если он не отвечает — завершает процесс.
func (h *host) quit() {
	h.mu.Lock()
	h.closing = true
	cmd, exited := h.cmd, h.exited
	h.mu.Unlock()
	if cmd == nil || exited || cmd.Process == nil {
		h.tray.close() // ещё скачивался Python или уже остановлен
		return
	}
	if _, err := h.call(http.MethodPost, "quit", nil, 3*time.Second); err != nil {
		_ = cmd.Process.Kill()
		return
	}
	time.AfterFunc(12*time.Second, func() {
		h.mu.Lock()
		done := h.exited
		h.mu.Unlock()
		if !done {
			_ = cmd.Process.Kill()
		}
	})
}

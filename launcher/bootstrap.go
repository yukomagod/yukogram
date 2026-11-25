package main

// Первая установка: скачиваем официальную «встраиваемую» сборку Python с python.org
// и кладём её в общую папку Yukogram (%LOCALAPPDATA%\Yukogram\runtime) — один раз для всех версий.
// Там же лежат данные (data): стиль, настройки и вход в Telegram. Ничего не ставится в систему.

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"
)

const appVersion = "1.24.0"

// Если первая версия почему-то недоступна — пробуем следующую.
var pythonVersions = []string{"3.12.10", "3.13.3", "3.11.9"}

var pythonBaseURL = "https://www.python.org/ftp/python"

const maxDownload = 200 << 20

func pythonURL(v string) string {
	return fmt.Sprintf("%s/%s/python-%s-embed-amd64.zip", pythonBaseURL, v, v)
}

func download(url string, progress func(done, total int64)) ([]byte, error) {
	client := &http.Client{Timeout: 15 * time.Minute}
	req, err := http.NewRequest(http.MethodGet, url, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", "Yukogram/"+appVersion)
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("сервер ответил %s", resp.Status)
	}
	var buf bytes.Buffer
	chunk := make([]byte, 64<<10)
	var done int64
	for {
		n, rerr := resp.Body.Read(chunk)
		if n > 0 {
			buf.Write(chunk[:n])
			done += int64(n)
			if done > maxDownload {
				return nil, errors.New("файл неожиданно большой")
			}
			if progress != nil {
				progress(done, resp.ContentLength)
			}
		}
		if rerr == io.EOF {
			break
		}
		if rerr != nil {
			return nil, rerr
		}
	}
	if resp.ContentLength > 0 && done != resp.ContentLength {
		return nil, errors.New("загрузка оборвалась")
	}
	return buf.Bytes(), nil
}

func unzipTo(data []byte, dir string) error {
	zr, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
	if err != nil {
		return fmt.Errorf("архив повреждён: %w", err)
	}
	root := filepath.Clean(dir) + string(os.PathSeparator)
	for _, f := range zr.File {
		target := filepath.Join(dir, filepath.FromSlash(f.Name))
		if !strings.HasPrefix(target, root) {
			return fmt.Errorf("подозрительный путь в архиве: %s", f.Name)
		}
		if f.FileInfo().IsDir() {
			if err := os.MkdirAll(target, 0o755); err != nil {
				return err
			}
			continue
		}
		if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
			return err
		}
		if err := extractFile(f, target); err != nil {
			return err
		}
	}
	return nil
}

func extractFile(f *zip.File, target string) error {
	rc, err := f.Open()
	if err != nil {
		return err
	}
	defer rc.Close()
	out, err := os.Create(target)
	if err != nil {
		return err
	}
	if _, err := io.Copy(out, rc); err != nil {
		out.Close()
		return err
	}
	return out.Close()
}

// Встраиваемый Python видит только пути из файла pythonXY._pth. Программа и её библиотеки
// добавляются в sys.path из main.py — так один Python подходит любой версии Yukogram.
func patchPth(runtimeDir string) error {
	matches, _ := filepath.Glob(filepath.Join(runtimeDir, "python3*._pth"))
	if len(matches) == 0 {
		return errors.New("в сборке Python нет файла ._pth")
	}
	orig, err := os.ReadFile(matches[0])
	if err != nil {
		return err
	}
	var lines []string
	for _, ln := range strings.Split(strings.ReplaceAll(string(orig), "\r\n", "\n"), "\n") {
		t := strings.TrimSpace(ln)
		if t == "" || strings.HasPrefix(t, "#") || t == "import site" {
			continue
		}
		lines = append(lines, t)
	}
	return os.WriteFile(matches[0], []byte(strings.Join(lines, "\r\n")+"\r\n"), 0o644)
}

func fileExists(p string) bool {
	st, err := os.Stat(p)
	return err == nil && !st.IsDir()
}

func runtimeReady(baseDir string) (string, bool) {
	rt := filepath.Join(baseDir, "runtime")
	py := filepath.Join(rt, "python.exe")
	return py, fileExists(py) && fileExists(filepath.Join(rt, ".ready"))
}

// ensureRuntime возвращает путь к python.exe; при первом запуске скачивает Python в папку runtime.
func ensureRuntime(baseDir string, progress func(version string, done, total int64)) (string, error) {
	if py, ok := runtimeReady(baseDir); ok {
		return py, nil
	}
	rt := filepath.Join(baseDir, "runtime")
	tmp := rt + ".download"
	var lastErr error
	for _, v := range pythonVersions {
		_ = os.RemoveAll(tmp)
		if err := os.MkdirAll(tmp, 0o755); err != nil {
			return "", fmt.Errorf("не могу создать папку %s: %w", tmp, err)
		}
		data, err := download(pythonURL(v), func(d, t int64) {
			if progress != nil {
				progress(v, d, t)
			}
		})
		if err != nil {
			lastErr = fmt.Errorf("Python %s: %w", v, err)
			continue
		}
		if err := unzipTo(data, tmp); err != nil {
			lastErr = err
			continue
		}
		if !fileExists(filepath.Join(tmp, "python.exe")) {
			lastErr = errors.New("в архиве нет python.exe")
			continue
		}
		if err := patchPth(tmp); err != nil {
			lastErr = err
			continue
		}
		if err := os.WriteFile(filepath.Join(tmp, ".ready"), []byte(v), 0o644); err != nil {
			return "", err
		}
		_ = os.RemoveAll(rt)
		var rerr error
		for i := 0; i < 20; i++ { // антивирус может ненадолго держать свежие файлы — пробуем несколько раз
			if rerr = os.Rename(tmp, rt); rerr == nil {
				break
			}
			time.Sleep(500 * time.Millisecond)
		}
		if rerr != nil {
			return "", fmt.Errorf("не могу переименовать папку runtime: %w", rerr)
		}
		return filepath.Join(rt, "python.exe"), nil
	}
	_ = os.RemoveAll(tmp)
	if lastErr == nil {
		lastErr = errors.New("нет подходящей версии")
	}
	return "", lastErr
}

// sharedBase — общая папка Yukogram для всех версий: %LOCALAPPDATA%\Yukogram.
// Если LOCALAPPDATA почему-то нет, всё живёт рядом с программой, как раньше.
func sharedBase(localAppData, exeDir string) string {
	if strings.TrimSpace(localAppData) == "" {
		return exeDir
	}
	return filepath.Join(localAppData, "Yukogram")
}

// pickRuntime ищет уже готовый Python: в общей папке, а потом рядом с программой (так было до версии 1.4).
func pickRuntime(base, exeDir string) (string, bool) {
	if py, ok := runtimeReady(base); ok {
		return py, true
	}
	if exeDir != base {
		if py, ok := runtimeReady(exeDir); ok {
			return py, true
		}
	}
	return "", false
}

// controlInfo — как достучаться до работающего Yukogram (версии 1.4 и новее пишут это в control.json).
type controlInfo struct {
	Secret  string `json:"secret"`
	Version string `json:"version"`
	PID     int    `json:"pid"`
}

func controlPath(base string) string { return filepath.Join(base, "control.json") }

func writeControl(base string, info controlInfo) error {
	b, _ := json.Marshal(info)
	tmp := controlPath(base) + ".tmp"
	if err := os.WriteFile(tmp, b, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, controlPath(base))
}

func readControl(base string) (controlInfo, bool) {
	var info controlInfo
	b, err := os.ReadFile(controlPath(base))
	if err != nil || json.Unmarshal(b, &info) != nil || info.Secret == "" || info.Version == "" {
		return controlInfo{}, false
	}
	return info, true
}

// removeControl убирает control.json, только если он наш (другая версия могла уже записать свой).
func removeControl(base, secret string) {
	if info, ok := readControl(base); ok && info.Secret == secret {
		_ = os.Remove(controlPath(base))
	}
}

// compareVersions сравнивает версии вида 1.4.0: -1, 0 или 1.
func compareVersions(a, b string) int {
	pa, pb := strings.Split(a, "."), strings.Split(b, ".")
	for i := 0; i < len(pa) || i < len(pb); i++ {
		var x, y int
		if i < len(pa) {
			fmt.Sscanf(pa[i], "%d", &x)
		}
		if i < len(pb) {
			fmt.Sscanf(pb[i], "%d", &y)
		}
		if x != y {
			if x < y {
				return -1
			}
			return 1
		}
	}
	return 0
}

// cleanEnv убирает переменные, которые могли бы сбить встроенный Python с толку.
func cleanEnv(env []string) []string {
	out := env[:0:0]
	for _, kv := range env {
		k := strings.ToUpper(strings.SplitN(kv, "=", 2)[0])
		if k == "PYTHONHOME" || k == "PYTHONPATH" || k == "PYTHONSTARTUP" || k == "PYTHONNOUSERSITE" {
			continue
		}
		out = append(out, kv)
	}
	return out
}

// Адрес, на котором работает интерфейс (Python записывает его в data/server.json).
func currentURL(baseDir string) string {
	data, err := os.ReadFile(filepath.Join(baseDir, "data", "server.json"))
	if err == nil {
		var info struct {
			URL string `json:"url"`
		}
		if json.Unmarshal(data, &info) == nil && strings.HasPrefix(info.URL, "http://127.0.0.1:") {
			return info.URL
		}
	}
	return "http://127.0.0.1:8765"
}

// Последние строки журнала — чтобы показать, почему Yukogram не запустился.
func tail(path string, n int) string {
	data, err := os.ReadFile(path)
	if err != nil {
		return ""
	}
	lines := strings.Split(strings.TrimRight(strings.ReplaceAll(string(data), "\r\n", "\n"), "\n"), "\n")
	if len(lines) > n {
		lines = lines[len(lines)-n:]
	}
	return strings.Join(lines, "\n")
}

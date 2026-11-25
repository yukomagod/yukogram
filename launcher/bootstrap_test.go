package main

import (
	"archive/zip"
	"bytes"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync/atomic"
	"testing"
)

func fakeEmbedZip(t *testing.T, extra map[string]string) []byte {
	t.Helper()
	var buf bytes.Buffer
	zw := zip.NewWriter(&buf)
	files := map[string]string{
		"python.exe":      "MZ fake",
		"pythonw.exe":     "MZ fake",
		"python312.dll":   "dll",
		"python312.zip":   "stdlib",
		"python312._pth":  "python312.zip\r\n.\r\n\r\n# Uncomment to run site.main() automatically\r\n#import site\r\n",
		"DLLs/_ssl.pyd":   "pyd",
		"Lib/placeholder": "x",
	}
	for k, v := range extra {
		files[k] = v
	}
	for name, body := range files {
		w, err := zw.Create(name)
		if err != nil {
			t.Fatal(err)
		}
		w.Write([]byte(body))
	}
	zw.Close()
	return buf.Bytes()
}

func TestEnsureRuntimeDownloadsPatchesAndFallsBack(t *testing.T) {
	good := fakeEmbedZip(t, nil)
	var hits int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		atomic.AddInt32(&hits, 1)
		if strings.Contains(r.URL.Path, "/3.12.10/python-3.12.10-embed-amd64.zip") {
			w.Header().Set("Content-Length", itoa(len(good)))
			w.Write(good)
			return
		}
		http.NotFound(w, r)
	}))
	defer srv.Close()
	pythonBaseURL = srv.URL
	pythonVersions = []string{"9.9.9", "3.12.10"} // первая версия «не существует» — должен взять вторую

	base := t.TempDir()
	var lastPct int64
	py, err := ensureRuntime(base, func(v string, done, total int64) { lastPct = done * 100 / total })
	if err != nil {
		t.Fatalf("ensureRuntime: %v", err)
	}
	if py != filepath.Join(base, "runtime", "python.exe") || !fileExists(py) {
		t.Fatalf("неверный путь к python: %s", py)
	}
	if lastPct != 100 {
		t.Fatalf("прогресс не дошёл до 100%%: %d", lastPct)
	}
	pth, _ := os.ReadFile(filepath.Join(base, "runtime", "python312._pth"))
	want := "python312.zip\r\n.\r\n"
	if string(pth) != want {
		t.Fatalf("._pth = %q, ожидалось %q", pth, want)
	}
	if v, _ := os.ReadFile(filepath.Join(base, "runtime", ".ready")); string(v) != "3.12.10" {
		t.Fatalf(".ready = %q", v)
	}
	if fileExists(filepath.Join(base, "runtime", "DLLs", "_ssl.pyd")) == false {
		t.Fatal("вложенные папки не распакованы")
	}
	if _, err := os.Stat(filepath.Join(base, "runtime.download")); !os.IsNotExist(err) {
		t.Fatal("временная папка не убрана")
	}
	before := atomic.LoadInt32(&hits)
	if _, err := ensureRuntime(base, nil); err != nil {
		t.Fatal(err)
	}
	if atomic.LoadInt32(&hits) != before {
		t.Fatal("повторный запуск не должен ничего скачивать")
	}
}

func TestEnsureRuntimeReportsErrors(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { http.NotFound(w, r) }))
	defer srv.Close()
	pythonBaseURL = srv.URL
	pythonVersions = []string{"3.12.10"}
	base := t.TempDir()
	_, err := ensureRuntime(base, nil)
	if err == nil || !strings.Contains(err.Error(), "404") {
		t.Fatalf("ожидалась ошибка 404, получено %v", err)
	}
	if _, err := os.Stat(filepath.Join(base, "runtime")); !os.IsNotExist(err) {
		t.Fatal("при ошибке папка runtime не должна появляться")
	}
}

func TestUnzipRejectsPathTraversal(t *testing.T) {
	var buf bytes.Buffer
	zw := zip.NewWriter(&buf)
	w, _ := zw.Create("../evil.txt")
	w.Write([]byte("x"))
	zw.Close()
	dir := t.TempDir()
	if err := unzipTo(buf.Bytes(), filepath.Join(dir, "rt")); err == nil {
		t.Fatal("архив с ../ должен отклоняться")
	}
	if fileExists(filepath.Join(dir, "evil.txt")) {
		t.Fatal("файл вылез за пределы папки")
	}
}

func TestCleanEnv(t *testing.T) {
	got := cleanEnv([]string{"PATH=x", "PYTHONHOME=C:\\py", "PythonPath=y", "HOME=z"})
	if strings.Join(got, ";") != "PATH=x;HOME=z" {
		t.Fatalf("cleanEnv = %v", got)
	}
}

func TestCurrentURLAndTail(t *testing.T) {
	base := t.TempDir()
	if u := currentURL(base); u != "http://127.0.0.1:8765" {
		t.Fatalf("по умолчанию: %s", u)
	}
	os.MkdirAll(filepath.Join(base, "data"), 0o755)
	os.WriteFile(filepath.Join(base, "data", "server.json"), []byte(`{"url": "http://127.0.0.1:8770", "pid": 1}`), 0o644)
	if u := currentURL(base); u != "http://127.0.0.1:8770" {
		t.Fatalf("из server.json: %s", u)
	}
	os.WriteFile(filepath.Join(base, "data", "server.json"), []byte(`{"url": "http://evil.com"}`), 0o644)
	if u := currentURL(base); u != "http://127.0.0.1:8765" {
		t.Fatalf("чужой адрес должен игнорироваться: %s", u)
	}
	p := filepath.Join(base, "log.txt")
	os.WriteFile(p, []byte("a\r\nb\r\nc\r\nd\r\n"), 0o644)
	if got := tail(p, 2); got != "c\nd" {
		t.Fatalf("tail = %q", got)
	}
}

func TestSharedBaseAndRuntimeChoice(t *testing.T) {
	exe := t.TempDir()
	if got := sharedBase("", exe); got != exe {
		t.Fatalf("без LOCALAPPDATA: %s", got)
	}
	local := t.TempDir()
	base := sharedBase(local, exe)
	if base != filepath.Join(local, "Yukogram") {
		t.Fatalf("общая папка: %s", base)
	}
	if _, ok := pickRuntime(base, exe); ok {
		t.Fatal("Python ещё не скачан — готового быть не должно")
	}
	// Python от старой версии рядом с программой подходит, пока нет общего
	old := filepath.Join(exe, "runtime")
	os.MkdirAll(old, 0o755)
	os.WriteFile(filepath.Join(old, "python.exe"), []byte("MZ"), 0o644)
	os.WriteFile(filepath.Join(old, ".ready"), []byte("3.12.10"), 0o644)
	if py, ok := pickRuntime(base, exe); !ok || py != filepath.Join(old, "python.exe") {
		t.Fatalf("старый Python не найден: %s %v", py, ok)
	}
	shared := filepath.Join(base, "runtime")
	os.MkdirAll(shared, 0o755)
	os.WriteFile(filepath.Join(shared, "python.exe"), []byte("MZ"), 0o644)
	os.WriteFile(filepath.Join(shared, ".ready"), []byte("3.12.10"), 0o644)
	if py, _ := pickRuntime(base, exe); py != filepath.Join(shared, "python.exe") {
		t.Fatalf("общий Python должен быть первым: %s", py)
	}
}

func TestControlFile(t *testing.T) {
	base := t.TempDir()
	if _, ok := readControl(base); ok {
		t.Fatal("control.json ещё нет")
	}
	if err := writeControl(base, controlInfo{Secret: "s1", Version: "1.5.0", PID: 42}); err != nil {
		t.Fatal(err)
	}
	info, ok := readControl(base)
	if !ok || info.Secret != "s1" || info.Version != "1.5.0" || info.PID != 42 {
		t.Fatalf("прочитано: %+v %v", info, ok)
	}
	removeControl(base, "чужой")
	if _, ok := readControl(base); !ok {
		t.Fatal("чужой секрет не должен удалять файл")
	}
	removeControl(base, "s1")
	if _, ok := readControl(base); ok {
		t.Fatal("свой файл должен удаляться")
	}
	os.WriteFile(controlPath(base), []byte("{oops"), 0o644)
	if _, ok := readControl(base); ok {
		t.Fatal("битый файл не должен читаться")
	}
}

func TestCompareVersions(t *testing.T) {
	cases := []struct {
		a, b string
		want int
	}{{"1.5.0", "1.4.0", 1}, {"1.4.0", "1.5.0", -1}, {"1.5.0", "1.5.0", 0}, {"1.10.0", "1.9.9", 1}, {"2", "1.99", 1}, {"1.5", "1.5.0", 0}}
	for _, c := range cases {
		if got := compareVersions(c.a, c.b); got != c.want {
			t.Fatalf("compareVersions(%s, %s) = %d, ожидалось %d", c.a, c.b, got, c.want)
		}
	}
}

func itoa(n int) string { return strconv.Itoa(n) }

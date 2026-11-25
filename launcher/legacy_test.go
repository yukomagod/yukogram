package main

import (
	"os"
	"path/filepath"
	"runtime"
	"testing"
)

func writeFile(t *testing.T, p, body string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(p, []byte(body), 0o644); err != nil {
		t.Fatal(err)
	}
}

func readFile(t *testing.T, p string) string {
	t.Helper()
	b, err := os.ReadFile(p)
	if err != nil {
		t.Fatalf("нет файла %s: %v", p, err)
	}
	return string(b)
}

func TestLegacyBase(t *testing.T) {
	if legacyBase("  ") != "" {
		t.Fatal("без LOCALAPPDATA старой папки нет")
	}
	if got := legacyBase(`C:\Users\x\AppData\Local`); got != filepath.Join(`C:\Users\x\AppData\Local`, "Dvoinik") {
		t.Fatalf("старая папка: %s", got)
	}
}

func TestMigrateWholeFolder(t *testing.T) {
	root := t.TempDir()
	old, base := filepath.Join(root, "Dvoinik"), filepath.Join(root, "Yukogram")
	writeFile(t, filepath.Join(old, "data", "telegram.session"), "session")
	writeFile(t, filepath.Join(old, "stt", "model.bin"), "model")
	if got := migrateBase(old, base, 1); got != base {
		t.Fatalf("данные должны быть в новой папке, а не %s", got)
	}
	if dirExists(old) {
		t.Fatal("старая папка должна исчезнуть")
	}
	if readFile(t, filepath.Join(base, "data", "telegram.session")) != "session" || readFile(t, filepath.Join(base, "stt", "model.bin")) != "model" {
		t.Fatal("не всё переехало")
	}
}

func TestMigrateIntoExistingFolderKeepsNewFiles(t *testing.T) {
	root := t.TempDir()
	old, base := filepath.Join(root, "Dvoinik"), filepath.Join(root, "Yukogram")
	writeFile(t, filepath.Join(old, "data", "settings.json"), "old settings")
	writeFile(t, filepath.Join(old, "webview", "a"), "old webview")
	writeFile(t, filepath.Join(old, "stt", "model.bin"), "model")
	os.MkdirAll(filepath.Join(base, "data"), 0o755) // пустая data — например, от неудачного запуска
	writeFile(t, filepath.Join(base, "webview", "a"), "new webview")
	if got := migrateBase(old, base, 1); got != base {
		t.Fatalf("данные должны быть в новой папке, а не %s", got)
	}
	if readFile(t, filepath.Join(base, "data", "settings.json")) != "old settings" {
		t.Fatal("пустая новая data должна уступить старой")
	}
	if readFile(t, filepath.Join(base, "webview", "a")) != "new webview" {
		t.Fatal("заполненное в новой папке трогать нельзя")
	}
	if readFile(t, filepath.Join(base, "stt", "model.bin")) != "model" {
		t.Fatal("распознавание речи не переехало")
	}
	if readFile(t, filepath.Join(old, "webview", "a")) != "old webview" {
		t.Fatal("то, что не перенесли, должно остаться в старой папке")
	}
}

func TestMigrateNothingToDo(t *testing.T) {
	root := t.TempDir()
	base := filepath.Join(root, "Yukogram")
	if got := migrateBase(filepath.Join(root, "Dvoinik"), base, 1); got != base {
		t.Fatalf("без старой папки — новая: %s", got)
	}
}

func TestMigrateBusyDataStaysInOldFolder(t *testing.T) {
	if runtime.GOOS != "windows" {
		t.Skip("занятый файл мешает переименованию только в Windows")
	}
	root := t.TempDir()
	old, base := filepath.Join(root, "Dvoinik"), filepath.Join(root, "Yukogram")
	writeFile(t, filepath.Join(old, "data", "telegram.session"), "session")
	writeFile(t, filepath.Join(old, "stt", "model.bin"), "model")
	f, err := os.Open(filepath.Join(old, "data", "telegram.session")) // «Двойник» ещё держит вход в Telegram
	if err != nil {
		t.Fatal(err)
	}
	got := migrateBase(old, base, 1)
	f.Close()
	if got != old {
		t.Fatalf("данные не переехали — работать надо в старой папке, а не %s", got)
	}
	if readFile(t, filepath.Join(old, "data", "telegram.session")) != "session" {
		t.Fatal("старые данные должны остаться целыми")
	}
	// в следующий раз, когда файл свободен, переезд доделывается
	if got := migrateBase(old, base, 1); got != base {
		t.Fatalf("второй запуск должен доделать переезд: %s", got)
	}
	if readFile(t, filepath.Join(base, "data", "telegram.session")) != "session" {
		t.Fatal("данные не переехали со второго раза")
	}
}

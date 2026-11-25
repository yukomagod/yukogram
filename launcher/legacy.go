package main

// Переезд со старого имени. Раньше Yukogram назывался «Двойник» (Dvoinik.exe) и держал данные, Python для
// распознавания речи и окно в %LOCALAPPDATA%\Dvoinik. При первом запуске Yukogram.exe переносит всё это
// в %LOCALAPPDATA%\Yukogram — стиль, настройки и вход в Telegram остаются на месте.

import (
	"os"
	"path/filepath"
	"strings"
	"time"
)

// legacyBase — общая папка, которую использовал «Двойник» ("" — если LOCALAPPDATA нет).
func legacyBase(localAppData string) string {
	if strings.TrimSpace(localAppData) == "" {
		return ""
	}
	return filepath.Join(localAppData, "Dvoinik")
}

func dirExists(p string) bool {
	st, err := os.Stat(p)
	return err == nil && st.IsDir()
}

func emptyDir(p string) bool {
	entries, err := os.ReadDir(p)
	return err == nil && len(entries) == 0
}

// renameRetry переименовывает с повторами: антивирус, индексатор или только что закрытое окно WebView2
// могут несколько секунд держать файлы.
func renameRetry(src, dst string, tries int) error {
	var err error
	for i := 0; i < tries; i++ {
		if err = os.Rename(src, dst); err == nil {
			return nil
		}
		time.Sleep(500 * time.Millisecond)
	}
	return err
}

// migrateBase переносит содержимое старой общей папки в новую. Если новой ещё нет — переименовывает папку целиком
// (мгновенно, на том же диске). Если есть — переносит то, чего в ней нет; пустые папки в новой не мешают,
// а то, что в новой уже заполнено, не трогается. Опустевшая старая папка удаляется.
// Возвращает папку, в которой теперь лежат данные: новую, а если данные перенести не вышло — старую.
func migrateBase(old, base string, tries int) string {
	if !dirExists(old) || old == base {
		return base
	}
	if !dirExists(base) {
		if err := renameRetry(old, base, tries); err == nil {
			return base
		}
		if err := os.MkdirAll(base, 0o755); err != nil {
			return old
		}
	}
	entries, err := os.ReadDir(old)
	if err != nil {
		return chooseBase(old, base)
	}
	for _, e := range entries {
		src, dst := filepath.Join(old, e.Name()), filepath.Join(base, e.Name())
		if _, err := os.Stat(dst); err == nil {
			if !e.IsDir() || !emptyDir(dst) {
				continue // в новой папке это уже есть — оставляем как есть
			}
			if os.Remove(dst) != nil {
				continue
			}
		}
		_ = renameRetry(src, dst, tries)
	}
	if emptyDir(old) {
		_ = os.Remove(old)
	}
	return chooseBase(old, base)
}

// chooseBase: данные (папка data) переехали — работаем в новой папке; нет — пока в старой, перенесём в следующий раз.
func chooseBase(old, base string) string {
	if dirExists(filepath.Join(base, "data")) && !emptyDir(filepath.Join(base, "data")) {
		return base
	}
	if dirExists(filepath.Join(old, "data")) {
		return old
	}
	return base
}

# Сторонний код

Библиотеки для окна программы (WebView2). Лежат здесь, чтобы Yukogram.exe собирался без интернета.

| Папка | Откуда | Лицензия |
|---|---|---|
| `go-webview2` | github.com/jchv/go-webview2, коммит 5659883 | MIT (`go-webview2/LICENSE`), WebView2Loader.dll — лицензия Microsoft (`webviewloader/sdk/LICENSE.txt`) |
| `sys` | golang.org/x/sys v0.30.0, только пакет `windows` | BSD (`sys/LICENSE`) |

Правки в `go-webview2` (помечены комментарием «Yukogram»):
- убрана загрузка WebView2Loader.dll из памяти (и библиотека go-winloader): Yukogram.exe кладёт DLL в свою папку и загружает её обычным способом;
- если WebView2 не запустился, библиотека не завершает программу (`log.Fatal`), а возвращает отказ — тогда Yukogram открывается в браузере;
- пустое окно при такой ошибке закрывается;
- обычное контекстное меню (копировать, вставить) включено всегда, инструменты разработчика — нет.

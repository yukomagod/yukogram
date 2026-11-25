module yukogram/launcher

go 1.24

require github.com/jchv/go-webview2 v0.0.0-20260205173254-5659883e1cdb

require golang.org/x/sys v0.30.0 // indirect

// Всё стороннее лежит в third_party — сборка не ходит в интернет
replace (
	github.com/jchv/go-webview2 => ./third_party/go-webview2
	golang.org/x/sys => ./third_party/sys
)

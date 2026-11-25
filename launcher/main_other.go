//go:build !windows

package main

import "fmt"

// Yukogram.exe собирается только для Windows; на других системах запускай python3 app/main.py.
func main() {
	fmt.Println("Этот файл — для Windows. На macOS и Linux запусти: python3 app/main.py")
}

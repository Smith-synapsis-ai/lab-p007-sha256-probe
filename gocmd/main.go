package main

import (
	"fmt"
	"runtime/debug"
)

func main() {
	info, ok := debug.ReadBuildInfo()
	if !ok {
		fmt.Println("no build info")
		return
	}
	for _, s := range info.Settings {
		if s.Key == "vcs.revision" {
			fmt.Println(s.Value)
		}
	}
}

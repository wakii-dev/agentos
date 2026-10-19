// Hide the console window on Windows release builds; the host is a GUI app and a
// stray console is also where stray output would end up.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    cowork::run();
}

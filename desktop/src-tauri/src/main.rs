// Sin consola en Windows para la versión release
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    kb_live_score_lib::run()
}

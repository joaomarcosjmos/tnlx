#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod commands;
mod engine;

fn main() {
    commands::run();
}

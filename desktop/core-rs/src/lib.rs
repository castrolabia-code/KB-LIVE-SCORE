//! KB LIVE SCORE — núcleo nativo compartido por la app Windows (Tauri).
pub mod engine;
pub mod error;
pub mod library;
pub mod package;
pub mod validate;

pub use error::{Error, Result};

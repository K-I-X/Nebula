//! Projects, as in ChatGPT: a named group of tasks with its own instructions and files, which every
//! task started in the project gets. Kept in <home>\projects.json.

use crate::strings;
use reach_core::{config, util};
use serde::{Deserialize, Serialize};
use tauri::Emitter;

#[derive(Serialize, Deserialize, Clone, Default, Debug, PartialEq)]
pub struct Project {
    #[serde(default)] pub id: String,
    pub name: String,
    #[serde(default)] pub instructions: String,
    #[serde(default)] pub files: Vec<String>,
}

fn path() -> std::path::PathBuf { config::home().join("projects.json") }
pub fn load() -> Vec<Project> { std::fs::read_to_string(path()).ok().and_then(|s| serde_json::from_str(&s).ok()).unwrap_or_default() }
pub fn get(id: &str) -> Option<Project> { if id.is_empty() { None } else { load().into_iter().find(|p| p.id == id) } }

fn save(all: &[Project]) -> Result<(), String> {
    std::fs::write(path(), serde_json::to_string_pretty(all).unwrap_or_default()).map_err(|e| e.to_string())?;
    if let Some(a) = crate::APP.get() { let _ = a.emit("projects", all); }
    Ok(())
}

/// The project's part of the system prompt.
pub fn prompt_block(p: &Project) -> String { strings::project_prompt(&p.name, p.instructions.trim()) }

/// A project as typed in the editor, checked: a name, short enough, not too many files.
pub fn clean(mut p: Project) -> Result<Project, String> {
    p.name = p.name.trim().chars().take(60).collect();
    if p.name.is_empty() { return Err(strings::PROJECT_NO_NAME.into()); }
    if p.instructions.chars().count() > 4000 { return Err(strings::PROJECT_TOO_LONG.into()); }
    p.files.retain(|f| !f.trim().is_empty());
    p.files.dedup();
    if p.files.len() > 10 { return Err(strings::attach_too_many(10)); }
    Ok(p)
}

#[tauri::command]
pub fn list_projects() -> Vec<Project> { load() }

/// Create (no id) or change a project. Returns it with its id.
#[tauri::command]
pub fn save_project(project: Project) -> Result<Project, String> {
    let mut p = clean(project)?;
    let mut all = load();
    match all.iter_mut().find(|x| !p.id.is_empty() && x.id == p.id) {
        Some(x) => *x = p.clone(),
        None => { p.id = format!("p{}", util::now_iso().replace([':', '-', '.'], "").replace('T', "")); all.push(p.clone()); }
    }
    save(&all)?;
    Ok(p)
}

/// Its tasks stay, outside any project.
#[tauri::command]
pub fn delete_project(id: String) -> Result<(), String> {
    let mut all = load();
    all.retain(|p| p.id != id);
    save(&all)
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn projects_need_a_name_and_stay_small() {
        assert!(clean(Project { name: "  ".into(), ..Default::default() }).is_err());
        let p = clean(Project { name: " Trip ".into(), files: vec!["a".into(), "a".into(), " ".into()], ..Default::default() }).unwrap();
        assert_eq!(p.name, "Trip");
        assert_eq!(p.files, vec!["a".to_string()]);
        assert!(clean(Project { name: "x".into(), instructions: "y".repeat(4001), ..Default::default() }).is_err());
    }
}

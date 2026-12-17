use crate::engine::Engine;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use tauri::{Manager, State};

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Target {
    group: String,
    service: String,
}

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
enum Operation {
    Up,
    Down,
    Restart,
    Check,
}

#[tauri::command]
async fn snapshot(engine: State<'_, Engine>, tick: Option<String>) -> Result<Value, &'static str> {
    if let Some(revision) = tick {
        return engine.send(json!({"op":"tick","revision":revision})).await;
    }
    engine.send(json!({"op":"snapshot"})).await
}

#[tauri::command]
async fn prepare(
    engine: State<'_, Engine>,
    kind: String,
    revision: String,
    mut payload: Value,
) -> Result<Value, &'static str> {
    if !matches!(
        kind.as_str(),
        "add" | "edit" | "remove" | "restore" | "import" | "pull" | "settings" | "document" | "merge"
    ) || !payload.is_object()
    {
        return Err("invalid");
    }
    let mut identity = None;
    if kind == "settings"
        && payload.as_object_mut().unwrap().remove("choose_identity") == Some(json!(true))
    {
        let Some(file) = rfd::AsyncFileDialog::new()
            .set_title("Escolher chave privada SSH")
            .pick_file()
            .await
        else {
            return Ok(Value::Null);
        };
        identity = Some(file.path().to_owned());
    }
    engine.send(json!({"op":"prepare","kind":kind,"revision":revision,"payload":payload,"identity":identity})).await
}

#[tauri::command]
async fn commit(engine: State<'_, Engine>, token: String) -> Result<Value, &'static str> {
    engine.send(json!({"op":"commit","token":token})).await
}

#[tauri::command]
async fn tools(
    engine: State<'_, Engine>,
    kind: String,
    revision: String,
    scope: Option<String>,
) -> Result<Value, &'static str> {
    let dialog = rfd::AsyncFileDialog::new();
    let (result, ext, name) = match kind.as_str() {
        "initialize" | "preferences" | "document" | "version" | "releases" => {
            return engine
                .send(json!({"op":kind,"revision":revision,"scope":scope}))
                .await
        }
        "export" => (
            engine
                .send(json!({"op":"export","revision":revision}))
                .await?,
            "md",
            "SKILL.md",
        ),
        "apex" | "report" => {
            let Some(files) = dialog.add_filter("JSON", &["json"]).pick_files().await else {
                return Ok(Value::Null);
            };
            let paths: Vec<_> = files.iter().map(|f| f.path()).collect();
            let value = engine
                .send(json!({"op":"apex","paths":paths,"html":kind=="report"}))
                .await?;
            if kind == "apex" {
                return Ok(value);
            }
            (value, "html", "apex.html")
        }
        _ => return Err("invalid"),
    };
    if result["ok"] != true {
        return Ok(result);
    }
    let Some(file) = rfd::AsyncFileDialog::new()
        .set_file_name(name)
        .add_filter(ext, &[ext])
        .save_file()
        .await
    else {
        return Ok(Value::Null);
    };
    if file.path().extension().and_then(|v| v.to_str()) != Some(ext) || file.path().is_symlink() {
        return Err("write");
    }
    file.write(result["text"].as_str().ok_or("protocol")?.as_bytes())
        .await
        .map_err(|_| "write")?;
    Ok(json!({"ok":true}))
}

#[tauri::command]
async fn doctor(engine: State<'_, Engine>) -> Result<Value, &'static str> {
    engine.send(json!({"op":"doctor"})).await
}

#[tauri::command]
async fn open_tunnel(
    engine: State<'_, Engine>,
    revision: String,
    target: Target,
    instance: String,
    scheme: String,
    path: String,
) -> Result<Value, &'static str> {
    if revision.len() != 64
        || instance.len() != 64
        || !matches!(scheme.as_str(), "http" | "https")
        || path.len() > 256
    {
        return Err("invalid");
    }
    engine
        .send(
            json!({"op":"open_tunnel","revision":revision,"target":target,
            "instance":instance,"scheme":scheme,"path":path}),
        )
        .await
}

#[tauri::command]
async fn operate(
    engine: State<'_, Engine>,
    op: Operation,
    revision: String,
    targets: Vec<Target>,
) -> Result<Value, &'static str> {
    if targets.is_empty() || revision.len() != 64 {
        return Err("invalid");
    }
    engine
        .send(json!({"op":op,"revision":revision,"targets":targets}))
        .await
}

#[tauri::command]
async fn select_source(engine: State<'_, Engine>, kind: String) -> Result<Value, &'static str> {
    let dialog = rfd::AsyncFileDialog::new();
    let choice = match kind.as_str() {
        "profile" => {
            dialog
                .set_title("Escolher pasta do perfil TN-LX")
                .pick_folder()
                .await
        }
        "csv" => dialog.add_filter("CSV", &["csv"]).pick_file().await,
        _ => return Err("invalid"),
    };
    let Some(choice) = choice else {
        return Ok(Value::Null);
    };
    engine
        .send(json!({"op":"selectSource","kind":kind,"path":choice.path()}))
        .await
}

pub fn run() {
    tauri::Builder::default()
        .manage(Engine::default())
        .invoke_handler(tauri::generate_handler![
            snapshot,
            doctor,
            operate,
            open_tunnel,
            select_source,
            prepare,
            commit,
            tools
        ])
        .build(tauri::generate_context!())
        .expect("Falha ao iniciar o TN-LX Desktop")
        .run(|app, event| {
            if let tauri::RunEvent::Exit = event {
                app.state::<Engine>().shutdown()
            }
        });
}

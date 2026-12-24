use memlib::memory::Mind;
use memlib::priming::{Budget, PrimeRequest};
use memlib::{Settings, Store, StorePaths};
use serde_json::{from_value, json};
use uuid::Uuid;

fn pinned(store: &mut Store, mind: &Mind, content: &str) -> Uuid {
    let body = from_value(json!({"kind":"fact", "content":content})).unwrap();
    let id = store.remember(mind, body).unwrap();
    store.pin(mind, id, true).unwrap();
    id
}

#[test]
fn reopen_without_the_index_preserves_edits_and_isolates_minds() {
    let dir = tempfile::tempdir().unwrap();
    let paths = StorePaths::under(dir.path());
    let agent = Mind::parse("chief").unwrap();
    let other = Mind::parse("writer").unwrap();
    let mut store = Store::open(&paths, Settings::default()).unwrap();
    let id = pinned(&mut store, &agent, "first");
    let edit = from_value(json!({"content":"revised"})).unwrap();
    store.edit(&agent, id, edit).unwrap();
    drop(store);
    std::fs::remove_file(&paths.index).unwrap();
    let mut store = Store::open(&paths, Settings::default()).unwrap();
    assert!(store.read(&other, id).is_err());
    assert!(store.forget(&other, id).is_err());
    let memory = store.read(&agent, id).unwrap();
    assert_eq!(memory.content, "revised");
    assert!(memory.pinned);
    store.forget(&agent, id).unwrap();
    drop(store);
    let mut store = Store::open(&paths, Settings::default()).unwrap();
    assert!(store.read(&agent, id).is_err());
}

#[test]
fn person_memory_requires_explicit_inclusion_even_after_a_combined_prime() {
    let dir = tempfile::tempdir().unwrap();
    let paths = StorePaths::under(dir.path());
    let agent = Mind::parse("chief").unwrap();
    let mut store = Store::open(&paths, Settings::default()).unwrap();
    let id = pinned(&mut store, &Mind::person(), "private");
    let own = pinned(&mut store, &agent, "local");
    let request = || PrimeRequest {
        decision_id: Uuid::now_v7(),
        channel_id: None,
        text: "private prompt".to_owned(),
        subject_ids: vec![],
        budget: Budget::DEFAULT,
        standing_hash: None,
    };
    let both = store.prime_with_person(&agent, &request()).unwrap();
    assert!(both.standing.items.iter().any(|(item, _)| item.id == id));
    let one = store.prime(&agent, &request()).unwrap();
    assert!(one.standing.items.iter().any(|(item, _)| item.id == own));
    for layer in one.all() {
        assert!(layer.items.iter().all(|(item, _)| item.mind == agent));
    }
    assert!(
        !std::fs::read_to_string(paths.log)
            .unwrap()
            .contains("private")
    );
}

#[test]
fn only_one_writer_can_own_the_same_minds() {
    let dir = tempfile::tempdir().unwrap();
    let paths = StorePaths::under(dir.path());
    let first = Store::open(&paths, Settings::default()).unwrap();
    assert!(Store::open(&paths, Settings::default()).is_err());
    drop(first);
    assert!(Store::open(&paths, Settings::default()).is_ok());
}

#[test]
fn refuse_overlapping_files_or_symlinked_storage() {
    let dir = tempfile::tempdir().unwrap();
    let mut paths = StorePaths::under(dir.path());
    let alias = dir.path().join("alias");
    std::os::unix::fs::symlink(dir.path(), &alias).unwrap();
    assert!(Store::open(&StorePaths::under(alias), Settings::default()).is_err());
    assert!(!paths.minds.exists());
    let sentinel = dir.path().join("sentinel");
    std::fs::write(&sentinel, "untouched").unwrap();
    std::os::unix::fs::symlink(&sentinel, &paths.log).unwrap();
    assert!(Store::open(&paths, Settings::default()).is_err());
    paths.log.clone_from(&sentinel);
    paths.index.clone_from(&sentinel);
    assert!(Store::open(&paths, Settings::default()).is_err());
    assert_eq!(std::fs::read_to_string(sentinel).unwrap(), "untouched");
}

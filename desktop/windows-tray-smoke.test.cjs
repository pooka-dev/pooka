const assert = require("node:assert/strict");
const { DatabaseSync } = require("node:sqlite");
const test = require("node:test");
const { checklistContent, readPosts, verifyPosts } = require("./windows-tray-smoke.cjs");

test("tray evidence requires one checklist post per expected occurrence in the same room", (t) => {
  const db = new DatabaseSync(":memory:");
  t.after(() => db.close());
  db.exec(`
    CREATE TABLE monitor_runs (rule_id TEXT, status TEXT, occurrence TEXT);
    CREATE TABLE messages (conversation_id TEXT, role TEXT, model_name TEXT, content TEXT);
  `);
  const room = "11111111-1111-4111-8111-111111111111";
  const rule = "22222222-2222-4222-8222-222222222222";
  const first = "2026-11-30T10:06:00+00:00";
  const second = "2026-11-30T10:07:00+00:00";
  const addRun = db.prepare("INSERT INTO monitor_runs VALUES (?, ?, ?)");
  const addPost = db.prepare("INSERT INTO messages VALUES (?, 'assistant', 'local-schedule', ?)");
  const read = () => readPosts(db, room, rule);
  const expected = [first, second].map(Date.parse);

  addRun.run(rule.replaceAll("-", ""), "CHECKLIST_POSTED", first);
  addRun.run(rule.replaceAll("-", ""), "RUNNING", second);
  addPost.run(room.replaceAll("-", ""), checklistContent);
  addPost.run("elsewhere", checklistContent);
  verifyPosts(read(), [expected[0]]);
  assert.throws(() => verifyPosts(read(), expected), /expected occurrence/);

  addRun.run(rule.replaceAll("-", ""), "CHECKLIST_POSTED", second);
  addPost.run(room.replaceAll("-", ""), checklistContent);
  verifyPosts(read(), expected);
  addPost.run(room.replaceAll("-", ""), checklistContent);
  assert.throws(() => verifyPosts(read(), expected), /one post per occurrence/);
});

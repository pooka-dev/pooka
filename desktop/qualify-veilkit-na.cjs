const fs = require("node:fs");
const path = require("node:path");
const resolveVeilkitPin = require("./veilkit-pin.cjs");
const stageVeilkit = require("./stage-veilkit.cjs");

const [python, directory] = process.argv.slice(2);
if (!python || !directory) throw Error("Usage: node desktop/qualify-veilkit-na.cjs PYTHON NEW_DIRECTORY");
const stage = path.resolve(directory);
fs.mkdirSync(stage);
stageVeilkit(stage, python, stage, resolveVeilkitPin("na-qualification"));

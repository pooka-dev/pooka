const release = require("./veilkit-lock.json");
const qualification = require("./veilkit-qualification-lock.json");

module.exports = function resolveVeilkitPin(selection = process.env.POOKA_VEILKIT_PIN ?? "release") {
  switch (selection) {
    case "release":
      return release;
    case "qualification":
      return qualification;
    default:
      throw Error("POOKA_VEILKIT_PIN must be release or qualification");
  }
};

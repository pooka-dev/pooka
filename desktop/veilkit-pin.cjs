const release = require("./veilkit-lock.json");
const qualification = require("./veilkit-qualification-lock.json");
const naQualification = require("./veilkit-na-qualification-lock.json");

module.exports = function resolveVeilkitPin(selection = process.env.POOKA_VEILKIT_PIN ?? "release") {
  switch (selection) {
    case "release":
      return release;
    case "qualification":
      return qualification;
    case "na-qualification":
      return naQualification;
    default:
      throw Error("POOKA_VEILKIT_PIN must be release, qualification or na-qualification");
  }
};

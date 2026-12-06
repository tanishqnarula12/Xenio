const assert = require("assert");
const { slugify } = require("./slug");

assert.strictEqual(slugify("Hello World"), "hello-world");
assert.strictEqual(slugify("Hello   big World"), "hello-big-world");
console.log("ok");

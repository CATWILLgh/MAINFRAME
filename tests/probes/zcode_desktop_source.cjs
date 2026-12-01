const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

function readHostSource(resources) {
  const fd = fs.openSync(path.join(resources, 'app.asar'), 'r');
  function read(position, size) {
    const bytes = Buffer.alloc(size);
    assert.equal(fs.readSync(fd, bytes, 0, size, position), size);
    return bytes;
  }
  try {
    const header = read(0, 16);
    const size = header.readUInt32LE(12);
    assert.ok(size < 16 * 1024 * 1024);
    const entry = JSON.parse(read(16, size)).files.out.files.host.files['index.js'];
    assert.ok(entry.size < 4 * 1024 * 1024);
    return read(8 + header.readUInt32LE(4) + Number(entry.offset), entry.size);
  } finally {
    fs.closeSync(fd);
  }
}

function assertSkillContent({ discovery, visible, disabled }, { entry, skill, directory, entryPath, filesRead }) {
  assert.deepEqual(discovery.diagnostics, []);
  assert.equal(discovery.totalDiscovered, 1);
  assert.equal(discovery.skills[0].name, skill);
  assert.equal(discovery.skills[0].scope, 'user');
  assert.equal(discovery.skills[0].path, entryPath);
  assert.equal(discovery.skills[0].description, entry.match(/^description: (.+)$/m)[1]);
  assert.ok(visible.includes(entry.split(/^---$/m)[2].trim()));
  assert.ok(visible.includes('Base directory for this skill: ' + directory));
  assert.ok(!visible.includes('[Skill content truncated]'));
  assert.deepEqual([...new Set(filesRead)], [entryPath]);
  assert.deepEqual(disabled.skills, []);
}

module.exports = { readHostSource, assertSkillContent };

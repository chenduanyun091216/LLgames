const fs = require('node:fs');
const path = require('node:path');

if (process.env.CAPACITOR_PLATFORM_NAME !== 'android') process.exit(0);

const publicDir = path.join(__dirname, 'android/app/src/main/assets/public');
const archives = fs.readdirSync(publicDir).filter(name => /^ttgames-[a-f0-9]+\.tar\.gz$/.test(name));
if (archives.length !== 1) throw new Error('Android sync requires one bundled TTgames game archive');

// Android's asset merger treats .gz files as the uncompressed name.
// The bundled WebView uses the normal runtime files and reads the game archive as gzip itself.
for (const entry of fs.readdirSync(publicDir, {recursive: true, withFileTypes: true})) {
    if (!entry.isFile() || !entry.name.endsWith('.gz')) continue;
    const file = path.join(entry.parentPath, entry.name);
    if (fs.existsSync(file.slice(0, -3))) fs.unlinkSync(file);
}
const [archive] = archives;
const bundledName = archive.replace(/\.tar\.gz$/, '.tgz');
fs.renameSync(path.join(publicDir, archive), path.join(publicDir, bundledName));
for (const name of ['index.html', 'play.html', 'latest.html', 'sw.js']) {
    const file = path.join(publicDir, name);
    fs.writeFileSync(file, fs.readFileSync(file, 'utf8').replaceAll(archive, bundledName));
}

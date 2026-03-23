import express from 'express';
import { renderMedia, selectComposition } from '@remotion/renderer';
import { bundle } from '@remotion/bundler';
import { v4 as uuidv4 } from 'uuid';
import path from 'path';
import { fileURLToPath } from 'url';
import fs from 'fs';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const RENDERS_DIR = '/renders';
const PORT = 3001;
const API_TOKEN = process.env.RENDER_API_TOKEN || '';

const app = express();
app.use(express.json({ limit: '10mb' }));

// ── Auth middleware (only for write endpoints) ─────────────────────────────────
const requireToken = (req, res, next) => {
  if (!API_TOKEN) return next(); // no token configured = open (dev mode)
  const auth = req.headers['authorization'] || '';
  const token = auth.startsWith('Bearer ') ? auth.slice(7) : req.query.token;
  if (token !== API_TOKEN) return res.status(401).json({ error: 'Unauthorized' });
  next();
};

// In-memory job store
const jobs = new Map();
let serveUrl = null;

async function initBundle() {
  console.log('🔧 Bundling Remotion project...');
  serveUrl = await bundle({
    entryPoint: path.join(__dirname, 'src/index.jsx'),
    webpackOverride: (config) => config,
  });
  // Replace static copy of public/jobs with a symlink to live directory
  // so new job assets are accessible without rebundling
  const bundleJobsDir = path.join(serveUrl, 'public', 'jobs');
  const liveJobsDir = path.join(__dirname, 'public', 'jobs');
  try {
    if (fs.existsSync(bundleJobsDir)) {
      fs.rmSync(bundleJobsDir, { recursive: true, force: true });
    }
    fs.symlinkSync(liveJobsDir, bundleJobsDir);
    console.log('🔗 Symlinked bundle jobs →', liveJobsDir);
  } catch (err) {
    console.warn('⚠️  Could not symlink jobs dir:', err.message);
  }

  console.log('✅ Bundle ready:', serveUrl);
}

// ── GET / — HTML browse page ───────────────────────────────────────────────────
app.get('/', (req, res) => {
  const files = fs.existsSync(RENDERS_DIR)
    ? fs.readdirSync(RENDERS_DIR)
        .filter(f => f.endsWith('.mp4') || f.endsWith('.mov'))
        .map(f => {
          const stat = fs.statSync(path.join(RENDERS_DIR, f));
          const mb = (stat.size / 1024 / 1024).toFixed(1);
          const created = stat.birthtime.toLocaleString('en-US', { timeZone: 'UTC', dateStyle: 'medium', timeStyle: 'short' });
          return { name: f, mb, created };
        })
        .sort((a, b) => b.created.localeCompare(a.created))
    : [];

  const activeJobs = Array.from(jobs.values()).filter(j => j.status === 'rendering');
  const queuedJobs = Array.from(jobs.values()).filter(j => j.status === 'queued');

  const rows = files.map(f => `
    <tr>
      <td><a href="/renders/${encodeURIComponent(f.name)}" download>${f.name}</a></td>
      <td>${f.mb} MB</td>
      <td>${f.created} UTC</td>
      <td><a href="/renders/${encodeURIComponent(f.name)}" download>⬇ Download</a></td>
    </tr>`).join('');

  const jobRows = Array.from(jobs.entries()).slice(-10).reverse().map(([id, j]) => `
    <tr>
      <td>${j.filename}</td>
      <td class="status-${j.status}">${j.status}</td>
      <td>${j.progress ?? 0}%</td>
      <td>${j.startedAt?.slice(11,19) ?? ''} UTC</td>
    </tr>`).join('');

  res.setHeader('Content-Type', 'text/html');
  res.send(`<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Sagira · Renders</title>
  <meta http-equiv="refresh" content="15">
  <style>
    body { font-family: system-ui, sans-serif; background: #0d0d1a; color: #eee; margin: 0; padding: 24px; }
    h1 { color: #C9A227; margin-bottom: 4px; }
    .subtitle { color: #666; font-size: 14px; margin-bottom: 32px; }
    h2 { color: #C9A227; font-size: 16px; margin: 28px 0 10px; }
    table { width: 100%; border-collapse: collapse; font-size: 14px; }
    th { text-align: left; padding: 8px 12px; background: #1a1a2e; color: #C9A227; border-bottom: 1px solid #333; }
    td { padding: 8px 12px; border-bottom: 1px solid #1a1a2e; }
    tr:hover td { background: #111126; }
    a { color: #C9A227; text-decoration: none; }
    a:hover { text-decoration: underline; }
    .status-rendering { color: #4fc; font-weight: bold; }
    .status-done { color: #4f4; }
    .status-error { color: #f44; }
    .status-queued { color: #fa4; }
    .badge { display: inline-block; background: #1a1a2e; border: 1px solid #C9A227; border-radius: 20px; padding: 4px 14px; font-size: 13px; margin-right: 10px; }
    .empty { color: #555; font-style: italic; padding: 16px 0; }
    footer { margin-top: 40px; color: #333; font-size: 12px; }
  </style>
</head>
<body>
  <h1>@PhantomLegacies · Render Library</h1>
  <div class="subtitle">Auto-refreshes every 15s · Sagira Render Server v1.0</div>

  <div>
    <span class="badge">🟢 ${serveUrl ? 'Ready' : 'Bundling'}</span>
    <span class="badge">🎬 ${activeJobs.length} rendering</span>
    <span class="badge">⏳ ${queuedJobs.length} queued</span>
    <span class="badge">📁 ${files.length} files</span>
  </div>

  <h2>Rendered Videos</h2>
  ${files.length === 0
    ? '<p class="empty">No renders yet. Submit a job via POST /render.</p>'
    : `<table><thead><tr><th>Filename</th><th>Size</th><th>Created (UTC)</th><th>Action</th></tr></thead><tbody>${rows}</tbody></table>`
  }

  <h2>Recent Jobs</h2>
  ${jobs.size === 0
    ? '<p class="empty">No jobs yet.</p>'
    : `<table><thead><tr><th>File</th><th>Status</th><th>Progress</th><th>Started</th></tr></thead><tbody>${jobRows}</tbody></table>`
  }

  <footer>Sagira Remotion Renderer · <a href="/health">/health</a> · <a href="/compositions">/compositions</a> · <a href="/renders">/renders (JSON)</a></footer>
</body>
</html>`);
});

// ── POST /render (token-protected) ────────────────────────────────────────────
app.post('/render', requireToken, async (req, res) => {
  if (!serveUrl) return res.status(503).json({ error: 'Server still bundling — retry in a moment' });

  const { composition = 'HannibalRome', props = {}, outputFile, codec = 'h264' } = req.body;
  const jobId = uuidv4();
  const filename = outputFile || `render-${jobId}.mp4`;
  const outputPath = path.join(RENDERS_DIR, filename);

  jobs.set(jobId, { status: 'queued', composition, filename, outputPath, progress: 0, startedAt: new Date().toISOString() });
  res.status(202).json({ jobId, filename, status: 'queued' });

  (async () => {
    try {
      jobs.set(jobId, { ...jobs.get(jobId), status: 'rendering' });
      const comp = await selectComposition({ serveUrl, id: composition, inputProps: props });
      await renderMedia({
        composition: comp, serveUrl, codec,
        outputLocation: outputPath, inputProps: props, concurrency: 1, timeoutInMilliseconds: 120000, delayRenderTimeoutInMilliseconds: 120000,
        chromiumOptions: {
          disableWebSecurity: true,
          args: ['--disable-dev-shm-usage', '--no-sandbox', '--disable-setuid-sandbox'],
        },
        onProgress: ({ progress }) => {
          const pct = Math.round(progress * 100);
          jobs.set(jobId, { ...jobs.get(jobId), progress: pct });
          if (pct % 10 === 0) console.log(`  ${filename}: ${pct}%`);
        },
      });
      jobs.set(jobId, { ...jobs.get(jobId), status: 'done', progress: 100, completedAt: new Date().toISOString() });
      console.log(`✅ Done: ${filename}`);
    } catch (err) {
      console.error('❌ Render error:', err.message);
      jobs.set(jobId, { ...jobs.get(jobId), status: 'error', error: err.message });
    }
  })();
});

// ── GET endpoints (public) ────────────────────────────────────────────────────
app.get('/status/:jobId', (req, res) => {
  const job = jobs.get(req.params.jobId);
  if (!job) return res.status(404).json({ error: 'Job not found' });
  res.json(job);
});

app.get('/jobs', (req, res) => {
  res.json(Array.from(jobs.entries()).map(([id, j]) => ({ jobId: id, ...j })));
});

app.get('/renders', (req, res) => {
  const files = fs.readdirSync(RENDERS_DIR)
    .filter(f => f.endsWith('.mp4') || f.endsWith('.mov'))
    .map(f => {
      const stat = fs.statSync(path.join(RENDERS_DIR, f));
      return { filename: f, sizeMb: +(stat.size / 1024 / 1024).toFixed(1), created: stat.birthtime };
    })
    .sort((a, b) => new Date(b.created) - new Date(a.created));
  res.json(files);
});

app.get('/renders/:filename', (req, res) => {
  const fp = path.join(RENDERS_DIR, path.basename(req.params.filename));
  if (!fs.existsSync(fp)) return res.status(404).json({ error: 'File not found' });
  res.download(fp);
});

app.get('/compositions', async (req, res) => {
  if (!serveUrl) return res.status(503).json({ error: 'Still bundling' });
  try {
    const { getCompositions } = await import('@remotion/renderer');
    const comps = await getCompositions(serveUrl);
    res.json(comps.map(c => ({ id: c.id, width: c.width, height: c.height, fps: c.fps, durationInFrames: c.durationInFrames, durationSeconds: Math.round(c.durationInFrames / c.fps) })));
  } catch (err) { res.status(500).json({ error: err.message }); }
});

app.get('/health', (req, res) => {
  res.json({ status: serveUrl ? 'ready' : 'bundling', activeJobs: Array.from(jobs.values()).filter(j => j.status === 'rendering').length, totalJobs: jobs.size });
});

app.listen(PORT, '0.0.0.0', async () => {
  console.log(`🎬 Remotion render server on :${PORT}`);
  try { await initBundle(); } catch (err) { console.error('Bundle failed:', err.message); }
});

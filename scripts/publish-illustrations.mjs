import fs from 'node:fs';

// Only these additions belong to the December 2026 backfill.
const manifests = [
  'blog/2026-03-23-GCP/image-sources.json',
  'blog/2026-10-21-cdn-infrastructure/image-sources.json',
  'blog/2026-10-07-thread-was-java-python/image-sources.json',
  'blog/2026-11-03-ontology-rdf-owl-sparql-llm/image-sources.json',
  'blog/2026-11-16-https-tls-certificates/image-sources.json',
  'blog/2026-08-24-ADE/image-prompts.json',
  'blog/2026-09-28-iso인증-pm-개발보안/image-prompts.json',
  'blog/2026-10-26-rea-reverse-engineer-anything/image-prompts.json',
  'blog/2026-11-04-coding-agent-harness-app-launcher/image-prompts.json',
  'blog/2026-10-30-mcp-became-standard-2026/image-prompts.json',
  'blog/2026-11-09-custom-domain-email-spf-dkim-dmarc/image-prompts.json',
  'blog/2026-10-07-gradle-maven/image-prompts.json',
  'blog/2026-10-21-hermes-agent/image-prompts.json',
  'blog/2026-11-16-dns-domain-records-authoritative-server/image-prompts.json',
  'blog/2026-08-24-타임존완전정리/image-prompts.json',
  'blog/2026-12-28-robotics-01-what-is-a-robot/image-sources.json',
  'blog/2026-12-28-robotics-02-rigid-body-transforms/image-sources.json',
  'blog/2026-12-28-robotics-03-forward-kinematics/image-sources.json',
  'blog/2026-12-28-robotics-04-jacobian-inverse-kinematics/image-prompts.json',
  'blog/2026-12-28-robotics-05-dynamics/image-prompts.json',
  'blog/2026-12-28-robotics-06-control/image-sources.json',
  'blog/2026-12-28-robotics-07-state-estimation/image-sources.json',
  'blog/2026-12-28-robotics-08-slam/image-prompts.json',
  'blog/2026-12-28-robotics-09-motion-planning/image-prompts.json',
  'blog/2026-12-28-robotics-10-optimal-control-mpc/image-sources.json',
  'blog/2026-12-28-robotics-11-reinforcement-learning/image-prompts.json',
  'blog/2026-12-28-robotics-12-imitation-learning-papers/image-prompts.json',
  'blog/2026-12-28-robotics-13-sim-to-real-papers/image-prompts.json',
  'blog/2026-12-28-robotics-14-vla-papers/image-prompts.json',
  'blog/2026-12-28-robotics-15-camera-3d-perception/image-sources.json',
  'blog/2026-12-28-robotics-16-grasping/image-prompts.json',
  'blog/2026-12-28-robotics-17-tactile-contact-rich/image-prompts.json',
  'blog/2026-12-28-robotics-18-legged-locomotion/image-prompts.json',
  'blog/2026-12-28-robotics-19-whole-body-control/image-prompts.json',
  'blog/2026-12-28-robotics-20-mobile-navigation/image-sources.json',
  'blog/2026-12-28-robotics-21-world-models/image-prompts.json',
  'blog/2026-12-28-robotics-22-safe-robotics/image-prompts.json',
  'blog/2026-12-28-robotics-23-multi-robot/image-prompts.json',
  'blog/2026-12-28-robotics-24-llm-task-planning/image-prompts.json',
  'blog/2026-12-28-robot-imitation-learning/image-prompts.json',
  'blog/2026-12-28-sim-to-real-domain-randomization/image-prompts.json',
  'blog/2026-12-28-vla-robot-foundation-models/image-prompts.json',
];

// Add the figure at a unique paragraph in the published section. Do not replace
// the post with the repository version, or reinsert a figure removed by an editor.
export async function publishIllustrations(client) {
  await client.query('BEGIN');
  try {
    for (const manifest of manifests) {
      const { slug, file, heading, before, markdown } = JSON.parse(fs.readFileSync(manifest, 'utf8'));
      const directory = manifest.split('/')[1];
      const key = slug + ':illustration-20261231';
      const claimed = await client.query(
        'INSERT INTO repo_post_publications (slug) VALUES ($1) ON CONFLICT DO NOTHING RETURNING slug', [key],
      );
      if (!claimed.rowCount) continue;
      const { rows } = await client.query(
        "SELECT content FROM posts WHERE type = 'blog' AND slug = $1 FOR UPDATE", [slug],
      );
      // Admin-only articles may be absent in fresh installations.
      if (!rows.length) {
        await client.query('DELETE FROM repo_post_publications WHERE slug = $1', [key]);
        continue;
      }
      const body = rows[0].content;
      if (body.includes('/' + file + ')')) continue;
      const lines = body.split(/(?<=\n)/);
      const matches = [];
      let active = false;
      for (const [index, line] of lines.entries()) {
        if (/^#{1,3} /.test(line)) active = line.trimEnd() === heading;
        if (active && line.startsWith(before) && !lines[index - 1].trim()) matches.push(index);
      }
      if (matches.length !== 1) throw new Error('Review changed illustration anchor for ' + slug);
      const newline = body.includes('\r\n') ? '\r\n' : '\n';
      const block = markdown.replace('(./' + file + ')', '(/blog/' + directory + '/' + file + ')');
      lines.splice(matches[0], 0, block.replaceAll('\n', newline) + newline + newline);
      await client.query(
        "UPDATE posts SET content = $1, updated_at = now() WHERE type = 'blog' AND slug = $2",
        [lines.join(''), slug],
      );
      console.log('Inserted illustration for', slug);
    }
    await client.query('COMMIT');
  } catch (error) {
    await client.query('ROLLBACK');
    throw error;
  }
}

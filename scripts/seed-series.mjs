/** Additive migration and one-time membership import. Editor changes remain authoritative. */
import pg from 'pg';

if (!process.env.DATABASE_URL) {
  console.log('seed-series: DATABASE_URL 없음 → 스킵 (로컬 빌드)');
} else {
  const client = new pg.Client({ connectionString: process.env.DATABASE_URL });
  await client.connect();
  try {
    await client.query('BEGIN');
    await client.query("SELECT pg_advisory_xact_lock(hashtext('blog-series-v1'))");
    await client.query(`
      CREATE TABLE IF NOT EXISTS series (
        slug text PRIMARY KEY,
        title text NOT NULL,
        description text NOT NULL DEFAULT ''
      );
      ALTER TABLE posts ADD COLUMN IF NOT EXISTS series_slug text REFERENCES series(slug);
      ALTER TABLE posts ADD COLUMN IF NOT EXISTS series_order integer;
      CREATE UNIQUE INDEX IF NOT EXISTS posts_series_order_idx ON posts(series_slug, series_order);
      CREATE TABLE IF NOT EXISTS series_migrations (key text PRIMARY KEY);
    `);
    const claimed = await client.query("INSERT INTO series_migrations VALUES ('initial-memberships-v1') ON CONFLICT DO NOTHING RETURNING key");
    if (claimed.rowCount) {
      const entries = [
        ['langfuse-llm-architecture', 'Langfuse로 읽는 LLM 아키텍처',
          '하나의 인증서 질문에서 출발해 단일 모델 호출, RAG, 워크플로, 에이전트의 실행 과정을 추적합니다.',
          ['langfuse-first-llm-trace', 'langfuse-rag-context', 'langfuse-certificate-workflow', 'langfuse-agent-tool-choice']],
        ['moving-dev-environment', '개발 환경을 옮기며',
          '개발 환경을 옮기는 과정에서 마주친 문제와 검증 기준을 기록합니다. 데이터 이관부터 실제 전환과 롤백까지 이어갑니다.',
          ['mariadb-dev-migration']],
      ];
      for (const [slug, title, description, posts] of entries) {
        await client.query('INSERT INTO series (slug, title, description) VALUES ($1,$2,$3) ON CONFLICT DO NOTHING', [slug, title, description]);
        for (const [index, post] of posts.entries()) {
          await client.query("UPDATE posts SET series_slug=$1, series_order=$2 WHERE type='blog' AND slug=$3 AND series_slug IS NULL", [slug, index + 1, post]);
        }
      }
    }
    const roboticsClaimed = await client.query("INSERT INTO series_migrations VALUES ('robotics-ai-notes-v1') ON CONFLICT DO NOTHING RETURNING key");
    if (roboticsClaimed.rowCount) {
      const slug = 'robotics-ai-notes';
      await client.query('INSERT INTO series (slug, title, description) VALUES ($1,$2,$3) ON CONFLICT DO NOTHING', [
        slug,
        '로보틱스 AI 공부 노트',
        '로봇이 보고 판단하고 움직이는 방법을 공부하며 정리합니다. VLA 모델, 모방 학습, Sim-to-Real을 작은 Python 실험과 함께 살펴봅니다.',
      ]);
      const posts = ['vla-robot-foundation-models', 'robot-imitation-learning', 'sim-to-real-domain-randomization'];
      for (const [index, post] of posts.entries()) {
        await client.query("UPDATE posts SET series_slug=$1, series_order=$2 WHERE type='blog' AND slug=$3 AND series_slug IS NULL", [slug, index + 1, post]);
      }
    }
    await client.query('COMMIT');
    console.log('seed-series: migration complete (editor changes preserved)');
  } catch (error) {
    await client.query('ROLLBACK');
    throw error;
  } finally {
    await client.end();
  }
}

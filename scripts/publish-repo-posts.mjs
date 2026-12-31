/** Publish selected repository posts once; afterward, the database remains authoritative. */
import fs from 'node:fs';
import path from 'node:path';
import matter from 'gray-matter';
import pg from 'pg';
import { publishIllustrations } from './publish-illustrations.mjs';

const directories = [
  '2026-12-28-robotics-15-camera-3d-perception',
  '2026-12-28-robotics-16-grasping',
  '2026-12-28-robotics-17-tactile-contact-rich',
  '2026-12-28-robotics-18-legged-locomotion',
  '2026-12-28-robotics-19-whole-body-control',
  '2026-12-28-robotics-20-mobile-navigation',
  '2026-12-28-robotics-21-world-models',
  '2026-12-28-robotics-22-safe-robotics',
  '2026-12-28-robotics-23-multi-robot',
  '2026-12-28-robotics-24-llm-task-planning',
  '2026-12-28-robotics-01-what-is-a-robot',
  '2026-12-28-robotics-02-rigid-body-transforms',
  '2026-12-28-robotics-03-forward-kinematics',
  '2026-12-28-robotics-04-jacobian-inverse-kinematics',
  '2026-12-28-robotics-05-dynamics',
  '2026-12-28-robotics-06-control',
  '2026-12-28-robotics-07-state-estimation',
  '2026-12-28-robotics-08-slam',
  '2026-12-28-robotics-09-motion-planning',
  '2026-12-28-robotics-10-optimal-control-mpc',
  '2026-12-28-robotics-11-reinforcement-learning',
  '2026-12-28-robotics-12-imitation-learning-papers',
  '2026-12-28-robotics-13-sim-to-real-papers',
  '2026-12-28-robotics-14-vla-papers',
  '2026-12-28-vla-robot-foundation-models',
  '2026-12-28-robot-imitation-learning',
  '2026-12-28-sim-to-real-domain-randomization',
  '2026-12-16-mariadb-dev-migration',
  '2026-11-03-ontology-rdf-owl-sparql-llm',
  '2026-11-04-coding-agent-harness-app-launcher',
  '2026-11-16-dns-domain-records-authoritative-server',
  '2026-11-16-https-tls-certificates',
  '2026-11-16-local-rag-ollama',
  '2026-11-29-skills-vs-agents',
  '2026-11-30-kubernetes-service-types',
  '2026-12-03-langfuse-first-llm-trace',
  '2026-12-06-langfuse-rag-context',
  '2026-12-06-langfuse-certificate-workflow',
  '2026-12-07-langfuse-agent-tool-choice',
  '2026-12-07-kubernetes-ingress-gateway-api',
];

function resolveImages(content, directory) {
  // Alt text may contain one level of balanced brackets, e.g. ![Exp[licit] ...](./a.png).
  return content.replace(/(!\[(?:[^\[\]\n]|\[[^\]\n]*\])*\]\()([^)\s]+)([^)]*\))/g, (match, before, src, after) => {
    if (/^(?:[a-z][a-z\d+.-]*:|\/|#)/i.test(src)) return match;
    return `${before}/blog/${directory}/${src.replace(/^\.\//, '')}${after}`;
  });
}

if (!process.env.DATABASE_URL) {
  console.log('publish-repo-posts: DATABASE_URL 없음 → 스킵 (로컬 빌드)');
} else {
  const client = new pg.Client({ connectionString: process.env.DATABASE_URL });

  try {
    await client.connect();
    await client.query(`
      CREATE TABLE IF NOT EXISTS repo_post_publications (
        slug text PRIMARY KEY,
        published_at timestamptz NOT NULL DEFAULT now()
      )
    `);

    for (const directory of directories) {
      const file = path.join(process.cwd(), 'blog', directory, 'index.md');
      const { data, content } = matter(fs.readFileSync(file, 'utf8'));
      const slug = String(data.slug || directory.slice(11));

      await client.query('BEGIN');
      try {
        const claimed = await client.query(
          'INSERT INTO repo_post_publications (slug) VALUES ($1) ON CONFLICT DO NOTHING RETURNING slug',
          [slug],
        );
        if (claimed.rowCount) {
          await client.query(
            `INSERT INTO posts (type, slug, title, description, content, tags, authors, hero_image, date, comments)
             VALUES ('blog', $1, $2, $3, $4, $5::text[], $6::text[], NULL, $7, $8)
             ON CONFLICT (type, slug) DO NOTHING`,
            [
              slug,
              String(data.title || slug),
              String(data.description || ''),
              resolveImages(content, directory),
              Array.isArray(data.tags) ? data.tags.map(String) : [],
              Array.isArray(data.authors) ? data.authors.map(String) : [],
              directory.slice(0, 10),
              data.comments !== false,
            ],
          );
          console.log(`publish-repo-posts: ${slug} 최초 게시`);
        } else {
          console.log(`publish-repo-posts: ${slug} 이미 처리됨`);
        }
        await client.query('COMMIT');
      } catch (error) {
        await client.query('ROLLBACK');
        throw error;
      }
    }

    // Insert the new primer and move the existing introduction under its original heading.
    const primerRevision = 'kubernetes-ingress-gateway-api:concepts-v1';
    const previouslyApplied = await client.query(
      'SELECT 1 FROM repo_post_publications WHERE slug = $1', [primerRevision],
    );
    if (!previouslyApplied.rowCount) {
      const gatewayFile = path.join(process.cwd(), 'blog/2026-12-07-kubernetes-ingress-gateway-api/index.md');
      const gatewayBody = matter(fs.readFileSync(gatewayFile, 'utf8')).content;
      const controllerHeading = '## 제품 이름만으로는 컨트롤러를 구분할 수 없다\n\n';
      const [primer, ...afterHeading] = gatewayBody.split(controllerHeading);
      if (afterHeading.length !== 1 || !primer.includes('## Ingress와 Gateway는 각각 무엇인가')) {
        throw new Error('Gateway primer or controller heading is missing or ambiguous');
      }
      await client.query(
        `WITH revision AS (
           INSERT INTO repo_post_publications (slug) VALUES ($1)
           ON CONFLICT DO NOTHING RETURNING slug
         )
         UPDATE posts SET content = $2 || $3 || ltrim(replace(content, $3, ''), E'\\n'), updated_at = now()
         WHERE type = 'blog' AND slug = $4 AND EXISTS (SELECT 1 FROM revision)
           AND cardinality(string_to_array(content, $3)) = 2
           AND strpos(content, $5) = 0`,
        [primerRevision, primer, controllerHeading,
         'kubernetes-ingress-gateway-api', '## Ingress와 Gateway는 각각 무엇인가'],
      );
    }

    // Apply only the reviewed sentences to existing posts. Keep editor changes elsewhere.
    await client.query('BEGIN');
    try {
      const claim = await client.query(
        'INSERT INTO repo_post_publications (slug) VALUES ($1) ON CONFLICT DO NOTHING RETURNING slug',
        ['langfuse-series:review-volumes-1-2'],
      );
      if (claim.rowCount) {
        const edits = [
          [
            'langfuse-first-llm-trace',
            '검색기가 찾은 문장과 모델이 실제로 읽은 문장이 같았는지, 이번에 열어 본 바로 그 INPUT에서 대조할 수 있다.',
            '검색 결과의 원문이 모델 요청에도 들어갔는지, 같은 트레이스의 INPUT에서 대조할 수 있다. [2편에서 검색 결과와 실제 모델 입력 비교하기](/blog/langfuse-rag-context/)',
          ],
          [
            'langfuse-rag-context',
            '에서 로컬 모델은 첫 문장에서 “쓸 수 없다”고 답했다.',
            '에서 로컬 모델은 첫 문장에서 기본 도메인과 이름이 일치하지 않는다는 결론을 냈다.',
          ],
          [
            'langfuse-rag-context',
            '문서를 검색하는 것과 실행 시점의 상태를 도구로 조회하는 것은 그때부터 다른 문제다.',
            '3편에서는 같은 블로그 서버에 직접 TLS 연결을 열고, 인증서 조회가 실패한 요청에 모델 호출이 남는지도 확인했다. [3편에서 인증서 조회 워크플로 따라가기](/blog/langfuse-certificate-workflow/)',
          ],
        ];
        for (const [slug, before, after] of edits) {
          // Exactly one matching passage is required. Leave diverged editorial copy intact.
          const changed = await client.query(
            `UPDATE posts SET content = replace(content, $2, $3), updated_at = now()
             WHERE type = 'blog' AND slug = $1 AND cardinality(string_to_array(content, $2)) = 2`,
            [slug, before, after],
          );
          console.log(`publish-repo-posts: ${slug} reviewed passage ${changed.rowCount ? 'updated' : 'skipped'}`);
        }
      }
      await client.query('COMMIT');
    } catch (error) {
      await client.query('ROLLBACK');
      throw error;
    }

    // Replace only the old preview sentence in volume three on the first publication.
    const linked = await client.query(
      `WITH claimed AS (
         INSERT INTO repo_post_publications (slug) VALUES ($1)
         ON CONFLICT DO NOTHING RETURNING slug
       )
       UPDATE posts SET content = replace(content, $2, $3), updated_at = now()
       WHERE type = 'blog' AND slug = $4 AND EXISTS (SELECT 1 FROM claimed)
         AND cardinality(string_to_array(content, $2)) = 2`,
      ['langfuse-series:volume-4-link',
       '다음 편에서는 **어떤 도구가 필요한지 모델이 선택하게 하면, 앱에는 어떤 결정이 남는가**를 살펴본다.',
       '[마지막 4편에서는 같은 모델에 두 도구를 주고, 질문에 따라 어떤 호출을 제안했는지 확인한다.](/blog/langfuse-agent-tool-choice/)',
       'langfuse-certificate-workflow'],
    );
    if (linked.rowCount) console.log('publish-repo-posts: langfuse volume 4 link applied');

    // Add the requested illustration once without replacing later editor changes.
    const directory = '2026-11-16-local-rag-ollama';
    const illustrations = [
      ['local-rag-ollama:diagram-v1', '## 1. 이번에 만든 RAG의 범위', 'rag-pipeline.png'],
      ['local-rag-ollama:chunking-v1', '## 3. 문서를 어떻게 쪼갰는가', 'rag-chunking.png'],
      ['local-rag-ollama:grounding-v1', '## 6. 생성 모델에 전달한 근거와 출력 검사', 'rag-grounding.png'],
      ['local-rag-ollama:failures-v1', '## 7. 실제 질문으로 확인한 결과', 'rag-failures.png'],
    ];
    const source = matter(fs.readFileSync(path.join(process.cwd(), 'blog', directory, 'index.md'), 'utf8')).content;
    for (const [revision, anchor, filename] of illustrations) {
      if (source.split(anchor).length !== 2) throw new Error('RAG source anchor is missing or ambiguous');
      const section = source.slice(source.indexOf(anchor) + anchor.length).trimStart();
      const illustration = section.match(/^!\[[^\n]+\n\n\*[^\n]+\*/)?.[0];
      if (!illustration?.includes(`(./${filename})`)) throw new Error('RAG illustration source is missing');
      await client.query('BEGIN');
      try {
        const claimed = await client.query(
          'INSERT INTO repo_post_publications (slug) VALUES ($1) ON CONFLICT DO NOTHING RETURNING slug',
          [revision],
        );
        if (claimed.rowCount) {
          const result = await client.query(
            "SELECT content FROM posts WHERE type = 'blog' AND slug = $1 FOR UPDATE",
            ['local-rag-ollama'],
          );
          const current = result.rows[0]?.content;
          if (typeof current !== 'string') throw new Error('Published RAG post is missing');
          if (!current.includes(filename)) {
            if (current.split(anchor).length !== 2) throw new Error('RAG section anchor changed; review before adding illustration');
            await client.query(
              "UPDATE posts SET content = $1, updated_at = now() WHERE type = 'blog' AND slug = $2",
              [current.replace(anchor, `${anchor}\n\n${resolveImages(illustration, directory)}`), 'local-rag-ollama'],
            );
          }
          console.log(`publish-repo-posts: ${filename} applied`);
        }
        await client.query('COMMIT');
      } catch (error) {
        await client.query('ROLLBACK');
        throw error;
      }
    }
    // Fix the two chapter 3 captures whose bracketed alt text skipped path resolution on first publish.
    {
      const directory = '2026-12-28-robotics-03-forward-kinematics';
      await client.query('BEGIN');
      try {
        const claimed = await client.query(
          'INSERT INTO repo_post_publications (slug) VALUES ($1) ON CONFLICT DO NOTHING RETURNING slug',
          ['robotics-03-forward-kinematics:explicit-images-v1'],
        );
        if (claimed.rowCount) {
          for (const [alt, filename] of [
            ['서론 발췌: DH 접근의 한계', 'paper-explicit-dh-limits.png'],
            ['발췌: 기하적 방법은 좌표계 두 개만 필요하다', 'paper-explicit-two-frames.png'],
          ]) {
            await client.query(
              "UPDATE posts SET content = replace(content, $1, $2), updated_at = now() WHERE type = 'blog' AND slug = $3",
              [`![Exp[licit] 논문 ${alt}](./${filename})`, `![Explicit 논문 ${alt}](/blog/${directory}/${filename})`, 'robotics-03-forward-kinematics'],
            );
          }
          console.log('publish-repo-posts: robotics-03 explicit image paths fixed');
        }
        await client.query('COMMIT');
      } catch (error) {
        await client.query('ROLLBACK');
        throw error;
      }
    }
    // Revise part-1 robotics chapters once, only if the stored post is still the first-published text.
    const roboticsRevisions = [
      ['robotics-01-what-is-a-robot', '017d022f2891104b4dc3e5336d7ba292'],
      ['robotics-02-rigid-body-transforms', 'ad07bd4bcc25a63bd41367f6eb18356c'],
      ['robotics-03-forward-kinematics', 'da6c5ecf190a08679f1a69d22868ff35'],
      ['robotics-04-jacobian-inverse-kinematics', 'c7d01498597f015cbe1992e35172a86f'],
      ['robotics-05-dynamics', '6f64c44aecb31e3a77cfb9da29ec1749'],
      ['robotics-06-control', '7bc7429f13f2993e6b2aceec528aeae9'],
      ['robotics-07-state-estimation', 'e406965c9ed0428e743d13492f8345df'],
      ['robotics-08-slam', '2dcfc815208b2d7126c6777f9be6473a'],
      ['robotics-09-motion-planning', 'c91e860990ec23e21bfa9bdb25c86f1e'],
      ['robotics-10-optimal-control-mpc', '84069ff5ca936bf47fd876d1ee435417'],
      ['robotics-11-reinforcement-learning', '3eb631bc18b1cd19f86ae4949e2f4889'],
      ['robotics-12-imitation-learning-papers', 'f8749dec65eb0ae18ba703703e5d15c3'],
      ['robotics-13-sim-to-real-papers', '58d789c0eff8c4ca35d33487f20bad40'],
      ['robotics-14-vla-papers', '5ead018498393418ceea66c91674a6af'],
    ];
    for (const [slug, publishedMd5] of roboticsRevisions) {
      const directory = `2026-12-28-${slug}`;
      const { content } = matter(fs.readFileSync(path.join(process.cwd(), 'blog', directory, 'index.md'), 'utf8'));
      await client.query('BEGIN');
      try {
        const claimed = await client.query(
          'INSERT INTO repo_post_publications (slug) VALUES ($1) ON CONFLICT DO NOTHING RETURNING slug',
          [`${slug}:revision-2`],
        );
        if (claimed.rowCount) {
          const updated = await client.query(
            "UPDATE posts SET content = $1, updated_at = now() WHERE type = 'blog' AND slug = $2 AND md5(content) = $3",
            [resolveImages(content, directory), slug, publishedMd5],
          );
          console.log(`publish-repo-posts: ${slug} revision-2 ${updated.rowCount ? 'applied' : 'skipped (post changed since first publish)'}`);
        }
        await client.query('COMMIT');
      } catch (error) {
        await client.query('ROLLBACK');
        throw error;
      }
    }
    await publishIllustrations(client);
  } finally {
    await client.end();
  }
}

import { notFound } from 'next/navigation';
import type { Metadata } from 'next';
import { getSeriesBySlug } from '@/lib/series';
import { getPostBySlug, getPostLinks } from '@/lib/posts';
import BlogPostContent from '@/components/blog/BlogPostContent';
import { siteConfig } from '@/config/site';
import { absoluteUrl, articleAuthors, articleImages, serializeJsonLd } from '@/lib/seo';
import './brunch.css';
export const dynamic = 'force-dynamic';

export async function generateMetadata({ params }: { params: { slug: string } }): Promise<Metadata> {
  const slug = decodeURIComponent(params.slug);
  const post = await getPostBySlug(slug);
  if (!post) return {};
  const url = absoluteUrl(`/blog/${post.slug}/`);
  const images = articleImages(post.image, post.content, post.title);

  return {
    title: post.title,
    authors: articleAuthors(post.authors).map(author => ({ name: author.name, url: author.url })),
    description: post.description,
    keywords: [...post.tags, '정해영', 'hae02y', '기술블로그'],
    openGraph: {
      title: post.title,
      description: post.description,
      type: 'article',
      publishedTime: post.date ? new Date(post.date).toISOString() : undefined,
      modifiedTime: post.updatedAt,
      authors: articleAuthors(post.authors).map(author => author.name),
      tags: post.tags,
      url,
      siteName: siteConfig.title,
      locale: 'ko_KR',
      images,
    },
    twitter: {
      card: 'summary_large_image',
      title: post.title,
      description: post.description,
      images: images.map(({ url: imageUrl }) => imageUrl),
    },
    alternates: {
      canonical: url,
    },
  };
}

export default async function BlogPostPage({ params }: { params: { slug: string } }) {
  const slug = decodeURIComponent(params.slug);
  const post = await getPostBySlug(slug);
  if (!post) notFound();

  const [{ navigation, relatedPosts }, series] = await Promise.all([getPostLinks(post), post.seriesSlug ? getSeriesBySlug(post.seriesSlug) : undefined]);
  const url = absoluteUrl(`/blog/${post.slug}/`);
  const image = articleImages(post.image, post.content, post.title)[0].url;
  const jsonLd = {
    '@context': 'https://schema.org',
    '@type': 'BlogPosting',
    '@id': `${url}#article`,
    mainEntityOfPage: url,
    headline: post.title,
    description: post.description,
    image: [image],
    datePublished: post.date ? new Date(post.date).toISOString() : undefined,
    dateModified: post.updatedAt,
    inLanguage: 'ko-KR',
    keywords: post.tags,
    author: articleAuthors(post.authors),
    publisher: {
      '@type': 'Person',
      '@id': `${siteConfig.url}#person`,
      name: siteConfig.author.name,
      url: `${siteConfig.url}/about/`,
    },
    isPartOf: { '@id': `${siteConfig.url}#blog` },
  };

  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: serializeJsonLd(jsonLd) }}
      />
      <BlogPostContent post={post} navigation={navigation} relatedPosts={relatedPosts} series={series} />
    </>
  );
}

import { cn } from '@/lib/utils';
import { siteConfig } from '@/config/site';

interface SiteFooterProps {
  className?: string;
}

export default function SiteFooter({ className }: SiteFooterProps) {
  const year = new Date().getFullYear();

  return (
    <footer
      className={cn(
        'mx-auto w-full max-w-[760px] px-4 pb-10 pt-12 text-center',
        className,
      )}
    >
      <p className="m-0 font-mono text-[11px] leading-relaxed text-black/40 dark:text-white/40">
        © {year} {siteConfig.author.name}. All rights reserved.
      </p>
      <p className="m-0 mt-1 font-mono text-[11px] leading-relaxed text-black/40 dark:text-white/40">
        글과 이미지의 무단 전재·복제·재배포와 AI 학습 목적의 수집을 금합니다.
      </p>
    </footer>
  );
}

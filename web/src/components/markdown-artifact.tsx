/*
 *  Copyright 2026 The InfiniFlow Authors. All Rights Reserved.
 *
 *  Licensed under the Apache License, Version 2.0 (the "License");
 *  you may not use this file except in compliance with the License.
 *  You may obtain a copy of the License at
 *
 *      http://www.apache.org/licenses/LICENSE-2.0
 *
 *  Unless required by applicable law or agreed to in writing, software
 *  distributed under the License is distributed on an "AS IS" BASIS,
 *  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
 *  See the License for the specific language governing permissions and
 *  limitations under the License.
 */

import message from '@/components/ui/message';
import { downloadFileFromBlob } from '@/utils/file-util';
import request from '@/utils/request';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import styles from './next-markdown-content/index.module.less';
import { SafeImg } from './safe-img';

const basePath = (import.meta.env.BASE_URL || '/').replace(/\/$/, '');
const artifactPath = /^\/api\/v1\/documents\/artifact\//;

const withoutBasePath = (url: string) =>
  basePath && url.startsWith(`${basePath}/`) ? url.slice(basePath.length) : url;

export const isArtifactUrl = (url: unknown): url is string =>
  typeof url === 'string' && artifactPath.test(withoutBasePath(url));

const fetchArtifactResponse = async (url: string) => {
  const result = await request(`${basePath}${withoutBasePath(url)}`, {
    method: 'GET',
    responseType: 'blob',
  });
  if (result.response?.ok === false || !(result.data instanceof Blob)) {
    throw new Error('Artifact request did not return a file');
  }
  return result;
};

const fetchArtifactBlob = async (url: string): Promise<Blob> =>
  (await fetchArtifactResponse(url)).data as Blob;

const getArtifactName = (url?: string, fallback?: string) =>
  fallback || url?.split('/').pop()?.split('?')[0] || 'artifact';

/** Downloads attachment responses and previews other artifact blobs. */
export function ArtifactLink({
  href,
  className,
  children,
}: {
  href: string;
  className?: string;
  children: React.ReactNode;
}) {
  const handleClick = useCallback(
    async (e: React.MouseEvent<HTMLAnchorElement>) => {
      e.preventDefault();
      try {
        const response = await fetchArtifactResponse(href);
        const blob = response.data as Blob;
        const contentDisposition = response.response.headers.get(
          'content-disposition',
        );
        if (
          typeof contentDisposition === 'string' &&
          /^\s*attachment(?:;|$)/i.test(contentDisposition)
        ) {
          downloadFileFromBlob(blob, getArtifactName(href));
          return;
        }

        const objectUrl = URL.createObjectURL(blob);
        window.open(objectUrl, '_blank', 'noopener,noreferrer');
        window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60 * 1000);
      } catch {
        message.error('Failed to open artifact');
      }
    },
    [href],
  );

  return (
    <a href={href} className={className} onClick={handleClick}>
      {children}
    </a>
  );
}

function ArtifactImage({ src, alt }: { src: string; alt?: string }) {
  const [imageSrc, setImageSrc] = useState('');
  const { t } = useTranslation();

  useEffect(() => {
    let objectUrl = '';
    let active = true;

    const load = async () => {
      try {
        const blob = await fetchArtifactBlob(src);
        if (!active) return;
        if (!blob.type.startsWith('image/')) {
          throw new Error('Artifact request did not return an image');
        }
        objectUrl = URL.createObjectURL(blob);
        setImageSrc(objectUrl);
      } catch {
        if (active) message.error('Failed to load artifact image');
      }
    };

    load();

    return () => {
      active = false;
      if (objectUrl) {
        URL.revokeObjectURL(objectUrl);
      }
    };
  }, [alt, src]);

  const handleDownload = useCallback(async () => {
    try {
      const blob = await fetchArtifactBlob(src);
      downloadFileFromBlob(blob, getArtifactName(src, alt));
    } catch {
      message.error('Failed to download artifact');
    }
  }, [alt, src]);

  return (
    <span className={styles.artifactImageWrapper}>
      {imageSrc ? (
        <img src={imageSrc} alt={alt || ''} className={styles.artifactImage} />
      ) : (
        <span className={styles.artifactImage} />
      )}
      <button
        type="button"
        className={styles.artifactDownload}
        onClick={handleDownload}
      >
        {t('common.download')}
      </button>
    </span>
  );
}

export function MarkdownImage({
  src,
  alt,
  title,
  streaming,
}: React.ComponentProps<typeof SafeImg> & { streaming: boolean }) {
  if (!isArtifactUrl(src)) return <SafeImg src={src} alt={alt} title={title} />;
  // The artifact endpoint authorizes reads using the persisted message.
  return streaming ? <span>{alt}</span> : <ArtifactImage src={src} alt={alt} />;
}

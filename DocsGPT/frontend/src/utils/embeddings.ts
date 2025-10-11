import { Doc } from '../models/misc';

type DocSource = Doc | Doc[] | null | undefined;

function findDocModel(source: DocSource): string | undefined {
  if (!source) {
    return undefined;
  }

  if (Array.isArray(source)) {
    for (const doc of source) {
      const model = findDocModel(doc);
      if (model) {
        return model;
      }
    }
    return undefined;
  }

  if (typeof source.model === 'string') {
    const trimmed = source.model.trim();
    if (trimmed.length > 0) {
      return trimmed;
    }
  }

  return undefined;
}

export function resolveEmbeddingsName(
  envValue?: string,
  docs?: Doc[] | null,
  fallback?: DocSource,
): string | null {
  const envName = envValue?.trim();
  if (envName) {
    return envName;
  }

  const docModel = findDocModel(docs) ?? findDocModel(fallback);
  return docModel ?? null;
}

export function isDocUsingEmbedding(
  doc: Doc,
  embeddingsName: string | null,
): boolean {
  if (!embeddingsName) {
    return true;
  }

  const docModel = doc.model?.trim();
  if (!docModel) {
    return true;
  }

  return docModel.toLowerCase() === embeddingsName.trim().toLowerCase();
}

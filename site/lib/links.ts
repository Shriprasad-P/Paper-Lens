export const REPO_URL = "https://github.com/Shriprasad-P/Paper-Lens";

export function issueUrl(title: string, body: string): string {
  return `${REPO_URL}/issues/new?${new URLSearchParams({ title, body })}`;
}

export const REQUEST_URL = issueUrl("Paper request: ", "arXiv link:\n\nWhy it would help to explain this one:\n");

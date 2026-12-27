/**
 * Static defaults and suggested prompts for the NEXUS AI frontend.
 * Documents, indexing statuses, chat answers, and citations are fetched live
 * from the FastAPI backend (Phase 6).
 */

export const INITIAL_PROFILE = {
  name: 'Alex Morgan',
  role: 'Product Researcher',
  email: 'alex.morgan@research.local',
  workspaceName: 'Personal Research Library',
};

export const SUGGESTED_QUESTIONS = [
  {
    title: 'Summarize purpose',
    prompt: 'What is the main purpose and objective of this document?',
  },
  {
    title: 'Key methodology',
    prompt: 'Explain the primary analysis or methodology described in the document.',
  },
  {
    title: 'Find specific terms',
    prompt: 'What key variables, symbols, or definitions are explained?',
  },
  {
    title: 'Locate references',
    prompt: 'Are there any project URLs, links, or references included?',
  },
];

export const ROADMAP_PHASES = [
  { phase: 'Phase 1', title: 'React frontend prototype & design system', status: 'Completed' },
  { phase: 'Phase 2', title: 'Modular FastAPI backend service', status: 'Completed' },
  { phase: 'Phase 3', title: 'PyMuPDF extraction & word-based chunking', status: 'Completed' },
  { phase: 'Phase 4', title: 'Sentence Transformers embeddings & ChromaDB', status: 'Completed' },
  { phase: 'Phase 5', title: 'Google Gemini integration (google-genai SDK)', status: 'Completed' },
  { phase: 'Phase 6', title: 'Connect React UI to live RAG API', status: 'Completed' },
  { phase: 'Phase 7', title: 'Jupyter evaluation & retrieval notebooks', status: 'Completed' },
  { phase: 'Phase 8', title: 'Advanced research features & UI polish', status: 'Completed' },
  { phase: 'Phase 9', title: 'Repository packaging & deployment', status: 'Current' },
];

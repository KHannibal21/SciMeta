export interface PublicationMetadata {
  title: string;
  authors: string[];
  abstract: string;
  keywords: string[];
  doi?: string;
  language: string;
  year: number;
  citationsCount?: number;
  sections?: { title: string; content: string }[];
  references?: string[];
  domain?: string;
  classification?: string;
  status?: string;
}

export type PublicationFileType = 'pdf' | 'docx' | 'txt' | 'link' | string;

export interface Publication extends PublicationMetadata {
  id: string;
  fileType: PublicationFileType;
}

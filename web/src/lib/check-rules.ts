export const checkRules = [
  'ellipsis',
  'han-punctuation',
  'curly-quotes',
  'paragraph-lines',
  'list-spacing',
  'tree-comments',
  'forbidden-marker',
] as const;

export type CheckRule = (typeof checkRules)[number];

export const checkRuleLabels: Record<CheckRule, string> = {
  'ellipsis': 'Ellipsis',
  'han-punctuation': 'Han punctuation',
  'curly-quotes': 'Straight quotes',
  'paragraph-lines': 'Paragraph lines',
  'list-spacing': 'List spacing',
  'tree-comments': 'Tree comments',
  'forbidden-marker': 'Marker omitted',
};

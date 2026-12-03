"""AI investigation (advisory only): evidence pack, prompt, output schema, validation.

Pure code. The LLM never sees credentials or tools and never changes a decision: its
output is untrusted data that must cite evidence IDs which exist in the pack.
"""

import re
from typing import List

DEFAULT_SEPARATORS = ["\n\n", "\n", " ", ""]


class RecursiveCharacterChunker:
    """Splits text recursively on separators, producing chunks of a target
    size with configurable overlap between consecutive chunks."""

    def __init__(
        self,
        chunk_size: int = 500,
        chunk_overlap: int = 50,
        separators: List[str] | None = None,
    ) -> None:
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.separators = separators or DEFAULT_SEPARATORS

    def split(self, text: str) -> List[str]:
        if not text:
            return []
        return self._split(text, self.separators)

    def _split(self, text: str, separators: List[str]) -> List[str]:
        # Choose the first separator that actually appears in the text, split on
        # it, then recurse into any piece still larger than the chunk size.
        final: List[str] = []
        separator = separators[-1]
        new_separators: List[str] = []
        for i, cand in enumerate(separators):
            if cand == "":
                separator = cand
                break
            if re.search(re.escape(cand), text):
                separator = cand
                new_separators = separators[i + 1 :]
                break

        pieces = list(text) if separator == "" else text.split(separator)

        good_pieces: List[str] = []
        for piece in pieces:
            if len(piece) < self.chunk_size:
                good_pieces.append(piece)
            else:
                if good_pieces:
                    final.extend(self._merge(good_pieces, separator))
                    good_pieces = []
                if not new_separators:
                    final.append(piece)
                else:
                    final.extend(self._split(piece, new_separators))

        if good_pieces:
            final.extend(self._merge(good_pieces, separator))

        return final

    def _merge(self, pieces: List[str], separator: str) -> List[str]:
        # Combine small pieces into chunks up to chunk_size, keeping the last
        # chunk_overlap characters so context isn't lost across chunk boundaries.
        chunks: List[str] = []
        current: List[str] = []
        total = 0
        separator_len = len(separator)

        for piece in pieces:
            piece_len = len(piece)
            if total + piece_len + (separator_len if current else 0) > self.chunk_size:
                if current:
                    chunks.append(separator.join(current))
                    while total > self.chunk_overlap:
                        dropped = current.pop(0)
                        total -= len(dropped) + (separator_len if current else 0)
            current.append(piece)
            total += piece_len + (separator_len if len(current) > 1 else 0)

        if current:
            chunks.append(separator.join(current))

        return chunks
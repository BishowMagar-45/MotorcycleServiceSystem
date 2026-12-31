class TrieNode:

    def __init__(self):
        self.children = {}
        self.part_ids = set()


class SparePartTrie:

    def __init__(self):
        self.root = TrieNode()

    # Insert spare-part names and part numbers into the Trie.
    def insert(self, text, part_id):

        words = text.lower().split()

        for word in words:

            current = self.root

            for char in word:

                if char not in current.children:
                    current.children[char] = TrieNode()

                current = current.children[char]

                # Store the spare-part ID at every prefix node.
                current.part_ids.add(part_id)

    # Search for spare parts matching a word prefix.
    def search(self, prefix):

        prefix = prefix.lower().strip()

        if not prefix:
            return set()

        current = self.root

        for char in prefix:

            if char not in current.children:
                return set()

            current = current.children[char]

        return current.part_ids


class SearchTrie:

    def __init__(self):
        self.root = TrieNode()

    # Insert searchable invoice information into the Trie.
    def insert(self, text, record_id):

        if not text:
            return

        words = str(text).lower().split()

        for word in words:

            current = self.root

            for char in word:

                if char not in current.children:
                    current.children[char] = TrieNode()

                current = current.children[char]

                # Store the invoice record ID at every prefix node.
                current.part_ids.add(record_id)

    # Search invoice records using a word prefix.
    def search(self, prefix):

        prefix = str(prefix).lower().strip()

        if not prefix:
            return set()

        current = self.root

        for char in prefix:

            if char not in current.children:
                return set()

            current = current.children[char]

        return current.part_ids

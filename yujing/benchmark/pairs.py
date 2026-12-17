"""Keep contrasting conversations side-by-side without creating additional samples."""

from collections import defaultdict

from yujing.benchmark.quality import task
from yujing.domain.policy import CATS


class Paired:
    """Contrast identical replies with different contexts and explicit opposing labels."""

    def __init__(self, rows, encoded):
        self.sizes = [((len(e[0]) + 7) // 8) * 8 for e in encoded]
        groups = defaultdict(list)
        self.edges = defaultdict(list)
        for i, r in enumerate(rows):
            if task(r) == "full" and (r["risks"] or not r["uncertain"]):
                groups[(r["family"], r["turns"][-1])].append(i)
            else:
                groups[(i, None)].append(i)
        self.parts = list(groups.values())
        self.paired = 0
        for indices in self.parts:
            count = 0
            for pos in indices:
                for neg in indices:
                    if not rows[pos]["risks"] or rows[neg]["risks"]:
                        continue
                    for category in rows[pos]["risks"]:
                        self.edges[pos].append((neg, CATS.index(category)))
                        count += 1
            self.paired += int(count > 0)

    def batches(self, rng, budget, max_rows):
        parts = list(self.parts)
        rng.shuffle(parts)
        batches = []
        for j in range(0, len(parts), 512):
            current = []
            longest = 0
            window = sorted(parts[j : j + 512], key=lambda part: max(self.sizes[i] for i in part))
            for part in window:
                size = max(self.sizes[i] for i in part)
                if len(part) > max_rows or len(part) * size > budget:
                    raise ValueError("对照组超出一个批次的容量。")
                length = max(longest, size)
                if current and (
                    length * (len(part) + len(current)) > budget
                    or len(part) + len(current) > max_rows
                ):
                    batches.append(current)
                    current = []
                    longest = 0
                current.extend(part)
                longest = max(longest, size)
            if current:
                batches.append(current)
        rng.shuffle(batches)
        return batches

    def loss(self, raw, indices):
        from torch.nn.functional import softplus

        lookup = {k: j for j, k in enumerate(indices)}
        examples = [
            (i, lookup[neg], category)
            for pos, i in lookup.items()
            for neg, category in self.edges.get(pos, ())
        ]
        if not examples:
            return raw.new_zeros(())
        high, low, cat = zip(*examples)
        # Only the risk column for the explicitly contrasted category gets this gradient.
        delta = raw[list(high), list(cat)] - raw[list(low), list(cat)]
        return softplus(1.0 - delta).sum()

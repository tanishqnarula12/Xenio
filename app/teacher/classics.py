"""Classic interview problems (2026-12-08: "questions from LeetCode and GfG ... the ones asked in companies").

Only what is a fact goes here: each problem's well-known name, its LeetCode number and address, its difficulty there, and where it sits on
XENIO's roadmap. XENIO never copies a statement: the coach writes the same task in its own words, judge style, and checks every test by
running a reference solution (app/teacher/dsa.py). The link is shown once the learner has finished, because the problem's own page carries
solutions. No company is named: XENIO has no verified record of which company asked what.
"""

from __future__ import annotations

# (LeetCode number, name, address slug, difficulty, roadmap stage, roadmap idea)
CLASSICS: list[tuple[int, str, str, str, str, str]] = [
    (1, "Two Sum", "two-sum", "Easy", "arrays", "Counting with a hash map"),
    (217, "Contains Duplicate", "contains-duplicate", "Easy", "arrays", "Counting with a hash map"),
    (242, "Valid Anagram", "valid-anagram", "Easy", "arrays", "Counting with a hash map"),
    (128, "Longest Consecutive Sequence", "longest-consecutive-sequence", "Medium", "arrays", "Counting with a hash map"),
    (303, "Range Sum Query - Immutable", "range-sum-query-immutable", "Easy", "arrays", "Prefix sums"),
    (238, "Product of Array Except Self", "product-of-array-except-self", "Medium", "arrays", "Prefix sums"),
    (560, "Subarray Sum Equals K", "subarray-sum-equals-k", "Medium", "arrays", "Prefix sums"),
    (49, "Group Anagrams", "group-anagrams", "Medium", "arrays", "Sorting to find pairs and groups"),
    (347, "Top K Frequent Elements", "top-k-frequent-elements", "Medium", "arrays", "Sorting to find pairs and groups"),
    (125, "Valid Palindrome", "valid-palindrome", "Easy", "two_pointers", "Pointers from both ends"),
    (167, "Two Sum II - Input Array Is Sorted", "two-sum-ii-input-array-is-sorted", "Medium", "two_pointers", "Pointers from both ends"),
    (15, "3Sum", "3sum", "Medium", "two_pointers", "Pointers from both ends"),
    (11, "Container With Most Water", "container-with-most-water", "Medium", "two_pointers", "Pointers from both ends"),
    (42, "Trapping Rain Water", "trapping-rain-water", "Hard", "two_pointers", "Pointers from both ends"),
    (26, "Remove Duplicates from Sorted Array", "remove-duplicates-from-sorted-array", "Easy", "two_pointers", "Fast and slow pointers"),
    (287, "Find the Duplicate Number", "find-the-duplicate-number", "Medium", "two_pointers", "Fast and slow pointers"),
    (283, "Move Zeroes", "move-zeroes", "Easy", "two_pointers", "Partitioning in place"),
    (75, "Sort Colors", "sort-colors", "Medium", "two_pointers", "Partitioning in place"),
    (643, "Maximum Average Subarray I", "maximum-average-subarray-i", "Easy", "sliding_window", "Fixed-size window"),
    (239, "Sliding Window Maximum", "sliding-window-maximum", "Hard", "sliding_window", "Fixed-size window"),
    (121, "Best Time to Buy and Sell Stock", "best-time-to-buy-and-sell-stock", "Easy", "sliding_window", "Variable window: when to shrink"),
    (3, "Longest Substring Without Repeating Characters", "longest-substring-without-repeating-characters", "Medium", "sliding_window", "Variable window: when to shrink"),
    (209, "Minimum Size Subarray Sum", "minimum-size-subarray-sum", "Medium", "sliding_window", "Variable window: when to shrink"),
    (424, "Longest Repeating Character Replacement", "longest-repeating-character-replacement", "Medium", "sliding_window", "Window with counts"),
    (567, "Permutation in String", "permutation-in-string", "Medium", "sliding_window", "Window with counts"),
    (76, "Minimum Window Substring", "minimum-window-substring", "Hard", "sliding_window", "Window with counts"),
    (20, "Valid Parentheses", "valid-parentheses", "Easy", "stack", "Matching brackets"),
    (496, "Next Greater Element I", "next-greater-element-i", "Easy", "stack", "Monotonic stack"),
    (739, "Daily Temperatures", "daily-temperatures", "Medium", "stack", "Monotonic stack"),
    (84, "Largest Rectangle in Histogram", "largest-rectangle-in-histogram", "Hard", "stack", "Monotonic stack"),
    (150, "Evaluate Reverse Polish Notation", "evaluate-reverse-polish-notation", "Medium", "stack", "Evaluating expressions"),
    (224, "Basic Calculator", "basic-calculator", "Hard", "stack", "Evaluating expressions"),
    (704, "Binary Search", "binary-search", "Easy", "binary_search", "Searching a sorted array"),
    (33, "Search in Rotated Sorted Array", "search-in-rotated-sorted-array", "Medium", "binary_search", "Searching a sorted array"),
    (153, "Find Minimum in Rotated Sorted Array", "find-minimum-in-rotated-sorted-array", "Medium", "binary_search", "Searching a sorted array"),
    (34, "Find First and Last Position of Element in Sorted Array", "find-first-and-last-position-of-element-in-sorted-array", "Medium", "binary_search", "First and last position"),
    (875, "Koko Eating Bananas", "koko-eating-bananas", "Medium", "binary_search", "Binary search on the answer"),
    (1011, "Capacity To Ship Packages Within D Days", "capacity-to-ship-packages-within-d-days", "Medium", "binary_search", "Binary search on the answer"),
    (4, "Median of Two Sorted Arrays", "median-of-two-sorted-arrays", "Hard", "binary_search", "Binary search on the answer"),
    (206, "Reverse Linked List", "reverse-linked-list", "Easy", "linked_list", "Reversing a list"),
    (92, "Reverse Linked List II", "reverse-linked-list-ii", "Medium", "linked_list", "Reversing a list"),
    (25, "Reverse Nodes in k-Group", "reverse-nodes-in-k-group", "Hard", "linked_list", "Reversing a list"),
    (21, "Merge Two Sorted Lists", "merge-two-sorted-lists", "Easy", "linked_list", "Merging sorted lists"),
    (141, "Linked List Cycle", "linked-list-cycle", "Easy", "linked_list", "Finding a cycle"),
    (142, "Linked List Cycle II", "linked-list-cycle-ii", "Medium", "linked_list", "Finding a cycle"),
    (509, "Fibonacci Number", "fibonacci-number", "Easy", "recursion", "Recursion and base cases"),
    (78, "Subsets", "subsets", "Medium", "recursion", "Subsets and permutations"),
    (46, "Permutations", "permutations", "Medium", "recursion", "Subsets and permutations"),
    (39, "Combination Sum", "combination-sum", "Medium", "recursion", "Backtracking with pruning"),
    (79, "Word Search", "word-search", "Medium", "recursion", "Backtracking with pruning"),
    (51, "N-Queens", "n-queens", "Hard", "recursion", "Backtracking with pruning"),
    (94, "Binary Tree Inorder Traversal", "binary-tree-inorder-traversal", "Easy", "trees", "Tree traversals"),
    (102, "Binary Tree Level Order Traversal", "binary-tree-level-order-traversal", "Medium", "trees", "Tree traversals"),
    (104, "Maximum Depth of Binary Tree", "maximum-depth-of-binary-tree", "Easy", "trees", "Height, depth and diameter"),
    (543, "Diameter of Binary Tree", "diameter-of-binary-tree", "Easy", "trees", "Height, depth and diameter"),
    (124, "Binary Tree Maximum Path Sum", "binary-tree-maximum-path-sum", "Hard", "trees", "Height, depth and diameter"),
    (98, "Validate Binary Search Tree", "validate-binary-search-tree", "Medium", "trees", "Binary search trees"),
    (230, "Kth Smallest Element in a BST", "kth-smallest-element-in-a-bst", "Medium", "trees", "Binary search trees"),
    (703, "Kth Largest Element in a Stream", "kth-largest-element-in-a-stream", "Easy", "heaps", "Top k with a heap"),
    (215, "Kth Largest Element in an Array", "kth-largest-element-in-an-array", "Medium", "heaps", "Top k with a heap"),
    (973, "K Closest Points to Origin", "k-closest-points-to-origin", "Medium", "heaps", "Top k with a heap"),
    (23, "Merge k Sorted Lists", "merge-k-sorted-lists", "Hard", "heaps", "Merging sorted streams"),
    (295, "Find Median from Data Stream", "find-median-from-data-stream", "Hard", "heaps", "Running median"),
    (994, "Rotting Oranges", "rotting-oranges", "Medium", "graphs", "Shortest path with BFS"),
    (1091, "Shortest Path in Binary Matrix", "shortest-path-in-binary-matrix", "Medium", "graphs", "Shortest path with BFS"),
    (127, "Word Ladder", "word-ladder", "Hard", "graphs", "Shortest path with BFS"),
    (200, "Number of Islands", "number-of-islands", "Medium", "graphs", "Connected components"),
    (547, "Number of Provinces", "number-of-provinces", "Medium", "graphs", "Connected components"),
    (207, "Course Schedule", "course-schedule", "Medium", "graphs", "Topological order"),
    (210, "Course Schedule II", "course-schedule-ii", "Medium", "graphs", "Topological order"),
    (56, "Merge Intervals", "merge-intervals", "Medium", "greedy", "Merging intervals"),
    (57, "Insert Interval", "insert-interval", "Medium", "greedy", "Merging intervals"),
    (455, "Assign Cookies", "assign-cookies", "Easy", "greedy", "Greedy by sorting"),
    (55, "Jump Game", "jump-game", "Medium", "greedy", "Greedy by sorting"),
    (435, "Non-overlapping Intervals", "non-overlapping-intervals", "Medium", "greedy", "Scheduling"),
    (621, "Task Scheduler", "task-scheduler", "Medium", "greedy", "Scheduling"),
    (70, "Climbing Stairs", "climbing-stairs", "Easy", "dp1", "Simple recurrences"),
    (746, "Min Cost Climbing Stairs", "min-cost-climbing-stairs", "Easy", "dp1", "Simple recurrences"),
    (322, "Coin Change", "coin-change", "Medium", "dp1", "Simple recurrences"),
    (139, "Word Break", "word-break", "Medium", "dp1", "Simple recurrences"),
    (198, "House Robber", "house-robber", "Medium", "dp1", "Take it or skip it"),
    (213, "House Robber II", "house-robber-ii", "Medium", "dp1", "Take it or skip it"),
    (300, "Longest Increasing Subsequence", "longest-increasing-subsequence", "Medium", "dp1", "Longest increasing subsequence"),
    (62, "Unique Paths", "unique-paths", "Medium", "dp2", "Paths in a grid"),
    (64, "Minimum Path Sum", "minimum-path-sum", "Medium", "dp2", "Paths in a grid"),
    (1143, "Longest Common Subsequence", "longest-common-subsequence", "Medium", "dp2", "Longest common subsequence"),
    (72, "Edit Distance", "edit-distance", "Medium", "dp2", "Longest common subsequence"),
    (10, "Regular Expression Matching", "regular-expression-matching", "Hard", "dp2", "Longest common subsequence"),
    (416, "Partition Equal Subset Sum", "partition-equal-subset-sum", "Medium", "dp2", "Knapsack"),
    (518, "Coin Change II", "coin-change-ii", "Medium", "dp2", "Knapsack"),
    (136, "Single Number", "single-number", "Easy", "bits", "XOR and bit masks"),
    (191, "Number of 1 Bits", "number-of-1-bits", "Easy", "bits", "XOR and bit masks"),
    (338, "Counting Bits", "counting-bits", "Easy", "bits", "XOR and bit masks"),
    (268, "Missing Number", "missing-number", "Easy", "bits", "XOR and bit masks"),
    (1979, "Find Greatest Common Divisor of Array", "find-greatest-common-divisor-of-array", "Easy", "bits", "GCD, primes and modular arithmetic"),
    (204, "Count Primes", "count-primes", "Medium", "bits", "GCD, primes and modular arithmetic"),
    (50, "Pow(x, n)", "powx-n", "Medium", "bits", "GCD, primes and modular arithmetic"),
]


def link(slug: str) -> str:
    return f"https://leetcode.com/problems/{slug}/"


def label(number: int) -> str:
    return f"LeetCode #{number}"


def slug(title: str) -> str:
    """LeetCode's address for a problem from its name: lower case, words joined by hyphens, other signs dropped ("Pow(x, n)" -> powx-n)."""
    import re

    return re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9 -]", "", str(title).lower()).strip().replace(" ", "-"))

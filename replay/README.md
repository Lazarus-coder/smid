# MMLU letter extraction on fixed outputs

[Smid #81](https://github.com/skelf-labs/smid/pull/81) makes the standalone scan skip a lowercase `a` in prose. The cleanest control is 11,216 stored one-letter A–D answers. All produced the **same predictions** before and after the change. One other short answer changed from A to unparsed. It was already wrong.

Long explanations expose a tradeoff. Across 20,200 responses the patch **matched 53 more gold letters** but **agreed with the publisher's extraction 27 fewer times**. These measure different things. Picking a letter that happens to match the key can earn credit even when the model picked something else.

| Saved outputs | Count | Changed predictions | Gold matches before → after | Unparsed before → after | Matches to publisher extraction |
| --- | ---: | ---: | ---: | ---: | ---: |
| All short outputs | 11,236 | 1 | 6,872 → 6,872 | 19 → 20 | Unavailable |
| Exact A–D subset | 11,216 | 0 | 6,872 → 6,872 | 0 → 0 | Unavailable |
| All long responses | 20,200 | 2,351 | 14,379 → 14,432 | 83 → 1,833 | 16,281 → 16,254 of 20,008 |
| First response per long-form question | 202 | 20 | 143 → 145 | 2 → 17 | 159 → 161 of 202 |

**Uppercase articles remain ambiguous.** In a separate check, both versions returned `A` for `A tricky one, but B`. Without an explicit answer marker, the patched scan takes the first standalone uppercase choice, even when it starts a sentence. Changing just the initial letter to lowercase (`a tricky one, but B`) gave `A` before the patch and `B` after it. Both versions returned `B` for `A tricky one. Answer: B`.

## Where the scan changes

On the long inputs 363 scores changed from wrong to correct and 310 from correct to wrong. To isolate the behavior in [#16](https://github.com/skelf-labs/smid/issues/16), the diagnostic checks for an initial standalone lowercase `a` under the original scan's byte boundaries. This can also be a variable name. Two groups account for 2,261 of the 2,351 prediction changes.

* **568 A → B/C/D.** Gold matches rose from 102 to 340. For the 560 with a publisher label, agreement rose from 96 to 345.
* **1,693 A → unparsed.** The old A matched the gold letter 205 times and the publisher 277 times out of 1,574 available labels. Of these 1,693 responses, 943 include an answer marker followed by a LaTeX boxed letter. Neither parser specifically recognizes that syntax. The box may appear more than once or before the end. Its presence alone does not establish the intended final answer.

Smid's [HTTP smoke test](https://github.com/skelf-labs/smid/blob/df0580de25ea403976f50ae217e3003facbcb07e/crates/smid-bench/src/runner.rs#L427-L441) asks for one letter and caps generation at 16 tokens. The long prompts explicitly ask for step-by-step work. All 20,200 answers exceed 16 whitespace-delimited words. The 100 responses per question are correlated. The first-response row shows how much sample selection can matter. The publisher's extracted letters are a separate diagnostic and can themselves be wrong. These are parser checks only, with no estimate of an accuracy change on Smid's own prompts.

## Reproduce

Use a full checkout containing [the base](https://github.com/skelf-labs/smid/commit/df0580de25ea403976f50ae217e3003facbcb07e) and [the fix](https://github.com/Lazarus-coder/smid/commit/718cc829dc2eac4dc619e9673ae382bb98c8a493). From the repository root, with Rust 1.97.1 and Python 3.12 available, download these public files into a scratch directory. The replay checks both SHA-256 digests before reading the data.

```bash
set -euo pipefail
d=$(mktemp -d)
curl -fsSL --retry 2 'https://huggingface.co/datasets/xiaozheyao/mmlu_responses/resolve/36284fc22fd87fb1566cbcb2913d380b4cefba79/llm_responses_test.jsonl' -o "$d/small.jsonl"
curl -fsSL --retry 2 'https://huggingface.co/datasets/hazyresearch/MMLU_with_Llama_3.1_70B_Instruct_v1/resolve/ff7976bd295591717af8f4fc806504a76b8b328a/data/data-00000-of-00001.parquet?download=true' -o "$d/hazy70.parquet"
uv venv --python 3.12 "$d/env"
uv pip install --python "$d/env/bin/python" pyarrow==27.0.0
"$d/env/bin/python" -IB replay/compare.py "$d" > "$d/results.txt"
diff -u replay/observed.txt "$d/results.txt"
```

[compare.py](compare.py) compiles the exact `MmluResult`, `extract_answer` and `score_mmlu` definitions from Git into a temporary Rust binary with a small standard-input driver. UTF-8 response strings are length-prefixed. The Python checks recompute correct/incorrect from each emitted letter and the same gold key. Unparsed responses use Smid's `X` sentinel. No model runs or raw answer redistribution.

## Sources

* The [xiaozheyao/mmlu_responses card](https://huggingface.co/datasets/xiaozheyao/mmlu_responses/blob/36284fc22fd87fb1566cbcb2913d380b4cefba79/README.md) lists Apache-2.0. The whole test file contains four saved Llama outputs per question for 2,809 questions in 57 subjects. The card gives no prompt or decoding settings. The letters may already have been normalized.
* The [HazyResearch MMLU with Llama 3.1 70B Instruct v1 card](https://huggingface.co/datasets/hazyresearch/MMLU_with_Llama_3.1_70B_Instruct_v1/blob/ff7976bd295591717af8f4fc806504a76b8b328a/README.md) lists MIT. We used all 100 college mathematics and 102 college physics questions, each with 100 samples. See Saad-Falcon et al., [Shrinking the Generation-Verification Gap with Weak Verifiers](https://arxiv.org/abs/2506.18203), and the [original MMLU dataset](https://huggingface.co/datasets/cais/mmlu).

Prepared with Codex.

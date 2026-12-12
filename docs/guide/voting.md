# Voting

Open the [vote page](https://bench.hakula.xyz/vote/), choose a family, allow cookies, and complete first-visit verification if prompted. Private cases require an allowed identity on the private vote page.

Each pair shows two systems' different passing outputs for one case. Vote at most once per comparison. Select the Prompt bar's vote count to see how many remain. **No pairs left** means you have judged them all.

## Casting a Vote

Judge outputs A and B against the prompt and **What to check** (criteria the models never saw). The page hides system identities. Choose a verdict, optionally tag issues on each output, and submit.

| Key                     | Action                                                                 |
| ----------------------- | ---------------------------------------------------------------------- |
| `a` / `b`               | Choose A or B as better                                                |
| `t` / `x`               | Choose Tie or Both bad                                                 |
| `1` to `5` / `6` to `0` | Toggle issues 1 to 5 on A or B, respectively (in Issues popover order) |
| `Enter`                 | Submit from the pair background, or activate the focused control       |
| `s`                     | Skip to another case for the same two systems                          |
| `u`                     | Undo your latest eligible vote and reopen that pair                    |

Letter and digit shortcuts work while the voting panel has focus. Each new pair focuses the panel, while header controls and open popovers keep their own keyboard behavior.

Each family's **Issues** menu defines its available tags. Any issue you tag counts against that output regardless of your verdict.

**Render Markdown** formats both text panes, keeps raw HTML as text, and leaves images unloaded. By default the panes show verbatim replies.

## Changing or Recovering a Vote

**Skip** switches to a different case for the same two systems if one is available. **Undo** withdraws your latest eligible vote and reopens that pair. You can undo multiple eligible votes within 10 minutes of casting them.

Tabs share your current pair. Reloading restores the tab's draft. If another tab moves on, the page loads the current pair and tells you if it cleared an unsent choice.

On connection failure, **Retry vote** resends your choice and issue tags. **Retry next pair** retries loading after the vote is already saved.

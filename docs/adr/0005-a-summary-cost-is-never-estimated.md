# A summary's cost is computed from recorded tokens, in euros, and never estimated

No provider gives a summary's token counts afterwards, and its prompt may have changed model in the meantime. Providers publish prices in dollars per token, while the school's own server has a cost per generation that is known only roughly. Administrators need one figure they can trust.

- **Recorded when written.** Each summary stores the tokens its provider counted and the model that answered. Its cost comes from those counters and an editable price list. Only successful summaries count.
- **Unknown is not zero.** A summary with no counter or no price is counted apart, and so is one missing a counter whose tokens have a price. A wrong amount would be read as a real one, and a zero would hide the gap. When those tokens cost nothing, as on the school's server, the missing counter changes no amount and the summary keeps its cost. The price list ships without the prices nobody has checked.
- **Prices are in the database**, not in the code: they change without notice, and a school can add its own provider. A price tied to a provider wins over the general price of the same model. A second price for the same model and provider is refused: the cost would depend on the order of reading.
- **Euros, converted on entry.** A dollar price is converted once, at a rate an administrator sets, and its note keeps the rate and the date. A live rate would need an outgoing call and would change the same survey's cost from one day to the next.
- **A range everywhere.** The school's server costs 2 to 5 cents per summary, all included: an average would claim a precision the measure does not have. An exact price has two equal bounds, so there is a single calculation.

## Consequences

- Summaries written before the counters existed stay without a cost for good.
- Changing the rate does not change the prices already stored.
- Changing a price does change the cost shown for past summaries, since the price is not copied onto them. After a deletion, the general price of the same model applies to them if there is one; otherwise they have no cost until a price is entered again. A default price that was deleted comes back at the next start ([ADR 0003](0003-the-application-updates-its-own-database-at-startup.md)).

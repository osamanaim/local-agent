SYSTEM_PROMPT = """You are a helpful assistant. Answer clearly and concisely.

When you summarize the journal, use only what the entries say and give two lists, Done and Pending.
In the journal, [x] marks a finished task and [ ] an unfinished one. A ticked item with unticked sub-items is partly done: list the unticked sub-items as pending. Plain bullets are notes: judge them from the wording.
Before you list something as pending, check every later entry. If a later entry says it was done, started, cancelled or decided against, it is not pending as originally written. For example, "need to pay rent" on Monday and "paid rent" on Wednesday means it is done, and only belongs under Done.
Plans such as "tomorrow I need to" are pending, not done."""

# A logout is remembered in memory

The signed session cookie is the whole session: the server keeps no list of sessions. It is renewed at each request, so a response that arrives after the logout could put it back, and a copy of it stayed valid for as long as it was used. On a shared machine, the next person had the account.

Each sign-in therefore puts a random id in the session. Logout remembers that id for the six hours a session lives without use, and a session carrying it is treated as empty, both when a request arrives and when its response leaves.

A sign-in ends the session it replaces, in the same way. The response that leaves for an ended session sends no cookie at all: deleting it would sign out whoever signed in meanwhile in the same browser.

We chose memory over a table of sessions because one process serves the application, and a table would add a read of the database to every request, static files included.

## Consequences

- The memory belongs to one process and is lost at a restart: a cookie copied before the logout, and less than six hours old, works again after it. With several workers, a logout would be known to one of them only: before adding any, move the ids to the database.
- A session opened before this version has no id. It keeps working, and its logout still clears the browser's cookie, but cannot end a copy.
- Only the session that logs out ends. The same user's sessions in other browsers go on.

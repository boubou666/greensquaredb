# GreenSquareDB 🟩

A key/value database that stores data as **the number of times an imaginary developer committed each day**.
The commits are empty. There are no files. Only the overtime is real.

Please do not use this for anything.

## How it works

- A table is a year, from 1970 to last year.
- A table's rows are stored as JSON, and each byte is split into two hex digits.
- Each digit (0-15) is one day's number of empty, backdated commits.
- Monday to Saturday holds 3 bytes. Sunday is the checksum.
- Values are read **modulo 16**, because commits only go up. Changing a 9 to a 3 takes 10 more commits.
- So `delete` makes the database bigger.

`Hi!` is `48 69 21`, which takes 44 commits:

| Sun (checksum) | Mon | Tue | Wed | Thu | Fri | Sat |
|---|---|---|---|---|---|---|
| 14 | 4 | 8 | 6 | 9 | 2 | 1 |

A table holds roughly 150 bytes of JSON.

## Usage

Needs Python 3.9+ and git. There is nothing to install.

```sh
python greensquaredb.py insert 1987 name Greg
python greensquaredb.py select 1987
python greensquaredb.py update 1987 name Gregory
python greensquaredb.py delete 1987 name
python greensquaredb.py show 1987     # draw the green squares
python greensquaredb.py push          # commit the transaction, literally
python greensquaredb.py pull
```

This repo's `data` branch is a live demo: clone it and run `select 1987`.

## Green squares mode

By default, commits belong to Greg Square, who does not exist, so nobody's profile changes.
To store data on a real contribution graph, use a **dedicated account** and a separate repo:

1. Set `GSDB_EMAIL` to an email linked to that account.
2. Write with `--branch main`, in a repo whose default branch is `main`. GitHub ignores other branches.
3. Push, wait for GitHub to refresh, then read the profile itself with the `gh` CLI:

```sh
python greensquaredb.py --graph LOGIN select 1987
```

Any real activity on that account in a table's year corrupts the table. The checksum usually notices.

There is a live example on [@greensquaredb](https://github.com/greensquaredb)'s profile.
This reads the graph only, never the repo:

```sh
python greensquaredb.py --graph greensquaredb select 1987
```

## Tests

```sh
python -m unittest
```

# Privacy policy: Account Automation

_Last updated: 28 December 2026_

"Account Automation" is a Facebook app owned by Naveen Saini. Two tools use it to publish posts to Instagram.

## 1. Baat Zindagi Ki (this repository)

A script that publishes the owner's own posts to [@baatzindgiki.official](https://www.instagram.com/baatzindgiki.official/).
It has no login. It uses the owner's own account names and IDs, and access tokens that are kept as encrypted GitHub Actions secrets.

## 2. AiPostSocial (app.aipostsocial.workers.dev)

A website where the owner, and people the owner has invited, log in with Facebook and connect Instagram accounts that they manage.

**What it stores for a person who logs in**
- Facebook user ID and name, and a login session (one cookie).
- For each connected account: Instagram ID, username, profile picture and follower and post counts; the linked Page's ID and name;
  the Page access token, encrypted.
- The settings the person enters (such as topic, language and posting times), the posts made for them, and those posts' results
  (likes, comments, reach and views).

**What it is used for:** only to create, schedule and publish that person's posts and show them the results.

**Who can see it:** the person themselves and the owner of the tool. It is stored on Cloudflare. Posts are designed on GitHub Actions,
and the settings and text needed to write a post are sent to an AI text service. The data is not sold or used for advertising.

## Removing access and deleting data

- **Disconnect an account** in AiPostSocial: its stored token, settings, posts and results are deleted.
- **Remove the app** in Facebook settings under Business Integrations: its access tokens stop working.
- **Delete everything**, including your login record: message
  [@baatzindgiki.official](https://www.instagram.com/baatzindgiki.official/) on Instagram and ask for deletion.

import { useState } from "react";
import { qualifications } from "../applications";
import { MAX_CHOICES, payRange, postName, qualifies, type Post } from "../posts";

/** Up to five posts in order, limited to those the chosen qualification allows. */
export function PostChoices({ posts, qualification, first }: { posts: Post[]; qualification: string; first: string }) {
  const [chosen, setChosen] = useState<string[]>(() => [first, ...Array(MAX_CHOICES - 1).fill("")]);
  const open = posts.filter((p) => qualifies(qualification, p));
  const find = (code: string) => open.find((p) => p.code === code);

  return (
    <fieldset>
      <legend>4. Posts you are applying for</legend>
      {!qualification && <p className="muted">Choose your highest qualification first.</p>}
      {qualification && (
        <p className="muted">
          {open.length} posts are open to you. Choose up to {MAX_CHOICES}, most wanted first.{" "}
          <a href="/posts" target="_blank" rel="noreferrer">Read about all posts</a>
        </p>
      )}
      {chosen.map((value, i) => {
        const post = find(value);
        return (
          <label key={i}>
            Post preference {i + 1}{i > 0 && " (optional)"}
            <select
              name={`post${i + 1}`}
              required={i === 0}
              disabled={!qualification}
              value={post ? value : ""}
              onChange={(e) => setChosen(chosen.map((old, at) => (at === i ? e.target.value : old)))}
            >
              <option value="">Select a post</option>
              {open.map((p) => (
                <option key={p.code} value={p.code} disabled={p.code !== value && chosen.includes(p.code)}>
                  {postName(p)} ({p.vacancies})
                </option>
              ))}
            </select>
            {post && (
              <small>
                {post.description} {post.vacancies} vacancies · {qualifications[post.qualification]} or higher ·{" "}
                {payRange(post)}
              </small>
            )}
          </label>
        );
      })}
    </fieldset>
  );
}

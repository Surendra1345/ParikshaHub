import { useEffect, useState } from "react";

export interface Post {
  code: string;
  department: string;
  title: string;
  description: string;
  qualification: string;
  vacancies: number;
  monthly_pay: [number, number];
}

export const MAX_CHOICES = 5;

const LEVELS = ["10th", "12th", "diploma", "graduate", "postgraduate"];

export const qualifies = (qualification: string, post: Post) =>
  LEVELS.indexOf(qualification) >= LEVELS.indexOf(post.qualification);

export const payRange = (post: Post) =>
  post.monthly_pay.map((value) => `₹${value.toLocaleString("en-IN")}`).join(" – ") + " a month";

/** The application form with this post as the first preference. */
export const applyFor = (code: string) => `/apply?post=${encodeURIComponent(code)}`;

export const postName = (post: Post) => `${post.title}, ${post.department}`;

export function usePosts() {
  const [posts, setPosts] = useState<Post[]>([]);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    fetch("/api/registration/posts")
      .then((response) => (response.ok ? response.json() : Promise.reject(response.status)))
      .then(setPosts)
      .catch(() => setFailed(true));
  }, []);
  return { posts, failed };
}

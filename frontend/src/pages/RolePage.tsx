import { Link, useParams } from "react-router-dom";
import { roles } from "../roles";
import { NotFound } from "./NotFound";

export function RolePage() {
  const { roleId } = useParams();
  const role = roles.find((candidate) => candidate.id === roleId);
  if (!role) return <NotFound />;

  return (
    <>
      <h1>{role.name}</h1>
      <p>{role.summary}</p>
      <div className="table-scroll">
        <table>
          <thead>
            <tr><th scope="col">Task</th><th scope="col">Availability</th></tr>
          </thead>
          <tbody>
            {role.tasks.map((task) => (
              <tr key={task}>
                <td>{task}</td>
                <td>
                  {role.links?.[task] ? (
                    <Link to={role.links[task]}>Open</Link>
                  ) : (
                    <span className="badge pending">Not available yet</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

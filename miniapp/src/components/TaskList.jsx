import TaskCard from './TaskCard';

export default function TaskList({ tasks, empty, onOpen }) {
  if (tasks.length === 0) return <p className="empty">{empty}</p>;
  return (
    <ul className="task-list">
      {tasks.map((task) => (
        <li key={task.id}>
          <TaskCard task={task} onOpen={onOpen} />
        </li>
      ))}
    </ul>
  );
}

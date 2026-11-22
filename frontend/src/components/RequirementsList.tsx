interface RequirementsListProps {
  items: string[];
}

export default function RequirementsList({ items }: RequirementsListProps) {
  return (
    <ol className="verified-answer-requirements mt-3 list-decimal space-y-2 pl-6">
      {items.map((item, index) => (
        <li key={`${index}-${item}`} className="main-copy text-body">
          {item}
        </li>
      ))}
    </ol>
  );
}

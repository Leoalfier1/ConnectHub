interface RequirementsListProps {
  items: string[];
  focused?: boolean;
  focusLabel?: string;
}

export default function RequirementsList({ items, focused = false, focusLabel }: RequirementsListProps) {
  return (
    <div className={focused ? 'conversation-focus-block mt-3' : 'mt-3'}>
      {focused && focusLabel && (
        <p className="conversation-focus-tag mb-2 text-xs font-bold uppercase tracking-[0.14em] text-navy">
          {focusLabel}
        </p>
      )}
      <ol className="verified-answer-requirements list-decimal space-y-2 pl-6">
        {items.map((item, index) => (
          <li key={`${index}-${item}`} className="main-copy text-body">
            {item}
          </li>
        ))}
      </ol>
    </div>
  );
}

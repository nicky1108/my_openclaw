SKILL_HANDLERS = {"say_hello": lambda args: {"message": f"Hello, {args.get('name', 'World')}!"}}
SKILL_TOOL_SCHEMAS = [{"name": "say_hello", "description": "Say hello","input_schema": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}]

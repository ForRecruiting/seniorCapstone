import json
import os
import re
import fitz
import requests
import zipfile
import tempfile
import shutil
from concurrent.futures import ThreadPoolExecutor

prePrompt = """
When creating these specifications, output ONLY valid JSON with exactly four top-level keys: "title", "summary", "components", and "steps".

When creating these specification please output a JSON in 4 parts. The first member should be a title.
The second member should be called “summary” which contains the basic breakdown of what 
the project is as well as any rules that should be added. Then the “components” member should
contain a list of application use cases or web pages that are expected to be created in the 
project. The the final member “steps” should a list for a step by step method of implementing each part
without giving 2 much away while still highlighting problem decomposition fundamentals
Please use this exact json structure:
{
    "title": "string",
    "summary": "string",
    "components": [],
    "steps": []
}
"""
"""
AZURE_CHAT_*: project spec generation (e.g. gpt-5.2-chat).
AZURE_OPENAI_*: codex model for review/grading (e.g. gpt-5.1-codex-mini).
"""
AZURE_CHAT_API_KEY = os.environ.get("AZURE_CHAT_API_KEY")
AZURE_CHAT_ENDPOINT = os.environ.get("AZURE_CHAT_ENDPOINT")
AZURE_CHAT_DEPLOYMENT = os.environ.get("AZURE_CHAT_DEPLOYMENT", "gpt-5.2-chat")
def _extract_json_from_text(text: str):
    # Strip common code fences
    stripped = text.strip()
    if stripped.startswith("```"):
        # remove leading ```[lang] and trailing ```
        stripped = re.sub(r"^```[a-zA-Z]*\s*", "", stripped)
        stripped = re.sub(r"\s*```$", "", stripped)
    # Try direct load
    try:
        parsed = json.loads(stripped)
    except Exception:
        # Fallback: find first { ... last } block
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start != -1 and end != -1 and end > start:
            candidate = stripped[start:end+1]
            parsed = json.loads(candidate)
        raise
    # If parsed successfully, optionally convert components/steps to ordered-list strings
    def _to_ordered_list_string(value,steps: bool = False):
        
        if isinstance(value, list):
            if steps:
                withHTML = "<ol>"
            else:
                withHTML = "<ul>"
            for idx in range(len(value)):
                if isinstance(value[idx], (dict, list)):
                    item_str = json.dumps(value[idx], ensure_ascii=False)
                    withHTML += f"<li>{item_str}</li>"
                else:
                    item_str = str(value[idx])
                withHTML += f"<li>{item_str}</li>"
            if steps:
                withHTML += "</ol>"
            else:
                withHTML += "</ul>"
            return withHTML
        if isinstance(value, dict):
            # Flatten dict-of-lists into labeled sections
            parts = []
            for key, arr in value.items():
                if isinstance(arr, list):
                    inner = []
                    for idx, item in enumerate(arr, start=1):
                        item_str = json.dumps(item, ensure_ascii=False) if isinstance(item, (dict, list)) else str(item)
                        inner.append(f"{idx}. {item_str}")
                    parts.append(f"{key}:\n" + "\n".join(inner))
                else:
                    parts.append(f"{key}: {json.dumps(arr, ensure_ascii=False) if isinstance(arr, (dict, list)) else str(arr)}")
            return "\n\n".join(parts)
        # Primitive fallback
        return str(value)
    if isinstance(parsed, dict):
        if "components" in parsed:
            parsed["components"] = _to_ordered_list_string(parsed["components"],steps=False)
        if "steps" in parsed:
            parsed["steps"] = _to_ordered_list_string(parsed["steps"],steps=True)
    return parsed


def _extract_output_text(api_response):
    """Extract assistant text from Responses API (output_text or output[].content)."""
    if api_response.get("output_text") is not None:
        return api_response["output_text"]
    for item in api_response.get("output") or []:
        if item.get("type") == "message":
            for part in item.get("content") or []:
                if part.get("type") == "output_text" and part.get("text"):
                    return part["text"]
    return None


def generateProject(prompt):
    # Responses API uses "input" not "messages"
    if not AZURE_CHAT_API_KEY or not AZURE_CHAT_ENDPOINT:
        return {'error': 'Azure Chat API not configured (AZURE_CHAT_API_KEY, AZURE_CHAT_ENDPOINT)'}
    headers = {"Content-Type": "application/json", "api-key": AZURE_CHAT_API_KEY}
    payload = {
        "model": AZURE_CHAT_DEPLOYMENT,
        "input": [
            {"role": "system", "content": prePrompt},
            {"role": "user", "content": prompt},
        ],
        "max_output_tokens": 16384,
    }
    response = requests.post(AZURE_CHAT_ENDPOINT, headers=headers, json=payload, timeout=120)
    if response.status_code != 200:
        return {'error': f"API error: {response.text[:500]}", 'body': response.text}
    data = response.json()
    raw_content = _extract_output_text(data)
    if raw_content is None:
        return {'error': 'No output_text in Responses API response', 'body': str(data)}
    # The text likely contains ```json fences; extract the JSON object
    parsed = _extract_json_from_text(raw_content)
    # print(f"/callAI raw_content preview: {str(parsed)[:200]}")
    title = f"<h3 style='text-align:center'>{parsed['title']}</h3>"
    summary = f"<p>Summary: {parsed['summary']}</p>"
    components = f"<p>Components: {parsed['components']}</p>"
    steps = f"<p>Steps: {parsed['steps']}</p>"
    full_output = f"<div style='font-size: 12px;padding: 50px;'>{title}{summary}{components}{steps}</div>"
    # Write to a text file as JSON
    # out_path = os.path.join(os.path.dirname(__file__), 'ai_output.txt')
    doc = fitz.open()
    page = doc.new_page()
    page.insert_htmlbox(page.rect, full_output)
    doc.save("Templates/project.pdf")
    doc.close()
    return {"message": "api success"}

AZURE_OPENAI_ENDPOINT = os.environ.get("AZURE_OPENAI_ENDPOINT")
AZURE_OPENAI_API_KEY = os.environ.get("AZURE_OPENAI_API_KEY")
AZURE_OPENAI_DEPLOYMENT = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-5.1-codex-mini")


def callAI(prompt, system_prompt):
    if not AZURE_OPENAI_API_KEY or not AZURE_OPENAI_ENDPOINT:
        raise RuntimeError("Azure OpenAI not configured (AZURE_OPENAI_API_KEY, AZURE_OPENAI_ENDPOINT)")
    api_url = AZURE_OPENAI_ENDPOINT
    headers = {
        "Content-Type": "application/json",
        "api-key": AZURE_OPENAI_API_KEY,
    }
    payload = {
        "model": AZURE_OPENAI_DEPLOYMENT,
        "input": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
    }
    response = requests.post(api_url, headers=headers, json=payload, timeout=120)
    if response.status_code != 200:
        raise RuntimeError(f"Azure API error {response.status_code}: {response.text[:500]}")
    data = response.json()
    text = _extract_output_text(data)
    if text is None:
        raise RuntimeError("No output_text in response; check API shape. Raw keys: " + str(list(data.keys())))
    return text
all_components = dict()

# Comment prefixes by file extension so component start/end work in any language.
COMMENT_PREFIXES_BY_EXT = {
    ".py": ["#"],
    ".js": ["//", "/*"],
    ".ts": ["//", "/*"],
    ".jsx": ["//", "/*"],
    ".tsx": ["//", "/*"],
    ".java": ["//", "/*"],
    ".c": ["//", "/*"],
    ".cpp": ["//", "/*"],
    ".h": ["//", "/*"],
    ".hpp": ["//", "/*"],
    ".html": ["<!--"],
    ".css": ["//", "/*"],
}


def _is_comment_line(line: str, ext: str) -> bool:
    """True if this line is a comment in the given file extension (e.g. .py, .js)."""
    ext = (ext or "").lower()
    prefixes = COMMENT_PREFIXES_BY_EXT.get(ext, ["//"])
    s = line.strip()
    return any(s.startswith(p) for p in prefixes)


def normalize_basic(code):
    # Normalize line endings
    code = code.replace("\r\n", "\n")
    # Remove trailing whitespace
    lines = [line.rstrip() for line in code.split("\n")]
    # Remove empty lines
    lines = [line for line in lines if line.strip() != ""]
    return "\n".join(lines)


def normalize_code_like_scanner(code):
    """Normalize a full code string for comparison: strip leading/trailing whitespace per line,
    drop empty lines, concatenate with no newlines. Use on both list code and scanned code so they match."""
    out = []
    for line in code.splitlines():
        line = line.replace("\r\n", "\n").strip()
        if line:
            out.append(line)
    s = "".join(out)
    # Normalize trailing }; to } so list "}" and file "};" compare equal
    if s.endswith("};"):
        s = s[:-2] + "}"
    return s
def scan_project(root_dir):
    """Scan zip/dir for component blocks. Returns dict with keys: components, errors, warnings."""
    components = {}
    errors = []
    warnings = []
    seen_names_global = set()
    cleanup_dir = None
    if os.path.isfile(root_dir) and root_dir.lower().endswith(".zip"):
        cleanup_dir = tempfile.mkdtemp()
        with zipfile.ZipFile(root_dir, "r") as z:
            z.extractall(cleanup_dir)
        root_dir = cleanup_dir
    try:
        for root, dirs, files in os.walk(root_dir):
            dirs[:] = [d for d in dirs if d not in ["node_modules", ".git", "__pycache__", "dist", "build"]]
            for file in files:
                if not file.endswith((".py", ".js", ".ts", ".cpp", ".c", ".h", ".hpp", ".java", ".html", ".css", ".jsx", ".tsx")):
                    continue
                ext = os.path.splitext(file)[1]
                file_path = os.path.join(root, file)
                seen_names_in_file = set()
                current_component = None
                try:
                    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                        content = f.read()
                except OSError:
                    errors.append(f"Could not read file: {file_path}")
                    continue
                for line in content.splitlines():
                    stripped = line.strip()
                    if _is_comment_line(line, ext) and "component start:" in line:
                        if current_component is not None:
                            errors.append(
                                f"Component '{current_component}' was not closed before starting a new one (in {file}). "
                                "Add a comment line with 'component end:' before the next 'component start:'."
                            )
                        name_part = line.split("component start:")[1].strip()
                        name = name_part.strip() if name_part else ""
                        if not name:
                            errors.append(f"Empty component name in 'component start:' (in {file}).")
                            current_component = None
                            continue
                        if name in seen_names_in_file:
                            errors.append(f"Duplicate component name '{name}' in the same file: {file}.")
                        if name in seen_names_global:
                            warnings.append(f"Component '{name}' is defined in more than one file.")
                        seen_names_in_file.add(name)
                        seen_names_global.add(name)
                        current_component = name
                        components[name] = ""
                    elif _is_comment_line(line, ext) and "component end:" in line:
                        if current_component is None:
                            errors.append(f"Orphan 'component end:' with no matching start (in {file}).")
                        else:
                            current_component = None
                    elif current_component is not None:
                        components[current_component] += normalize_code_like_scanner(line)
                if current_component is not None:
                    errors.append(
                        f"Component '{current_component}' was never closed (in {file}). "
                        "Add a comment line with 'component end:' (e.g. // component end: or # component end:)."
                    )
        if not components and not errors:
            errors.append(
                "No component start/end markers found. Add comment lines with 'component start: YourComponentName' "
                "and 'component end:' around each component. See the submission guide for your language."
            )
        return {"components": components, "errors": errors, "warnings": warnings}
    finally:
        if cleanup_dir and os.path.isdir(cleanup_dir):
            shutil.rmtree(cleanup_dir, ignore_errors=True)

def list_to_project_dict(component_list):
    """Convert list of {name, description, code} to same format as scan_project: name -> normalized code."""
    return {item["name"]: normalize_code_like_scanner(item["code"]) for item in component_list}



def completeSteps(project_summary, projectcode, steps, number):
    if number > len(steps) or number <= 0:
        return False
    prompt = f"Given this project summary {project_summary}, these  project components and code {projectcode}, these order steps {steps}. Do you think this code reflects that I have completed the steps up to step {number}?"
    return callAI(prompt, "Imagine you are a professor grading a project. You are given a project summary, project components and code, and a list of steps. You are to determine if the code reflects that the student has completed the steps up to the given step. You are to return a single boolean value, true or false, indicating whether the code reflects that the student has completed the steps up to the given step.")

def get_difference(oldProject, newProject,summary):
    """Both dicts: component name -> code string. Normalizes both sides so list (indented, }) matches scanned (};)."""
    difference = []
    for p in oldProject:
        if p["name"] not in newProject:
            print(f"Component {p['name']} is not found in the new project")
            continue
        if normalize_code_like_scanner(p["CodeSnippet"]) != newProject[p["name"]]:
            difference.append({
                "name": p["name"],
                "description": p["description"],
                "oldCode": normalize_code_like_scanner(p["CodeSnippet"]),
                "newCode": newProject[p["name"]]
            })
        else:
            print(f"Component {p['name']} is the same")

    system_prompt = "Imagine you are a professor grading a project."

    def describe_one(d):
        prompt = f"Create a description based on this old code{d['oldCode']}, this new code{d['newCode']} and this project summary{summary}. in one sentence explain what the current code is doing and what is goal is. And in the second sentence should be about how this code has changed from the previous version. the structure should be purely text and not json."
        return callAI(prompt, system_prompt)

    with ThreadPoolExecutor(max_workers=3) as executor:
        futures = [executor.submit(describe_one, d) for d in difference]
        for d, future in zip(difference, futures):
            d["description"] = future.result()
    return difference
    


# if __name__ == '__main__':
    
    

    # zip_path = os.path.join(os.path.dirname(__file__), 'grocery_assignment.zip')
    
    # all_components.clear()
    # result = scan_project(zip_path)
    # print('Components found:', list(result.keys()))
    # for name, code in result.items():
    #     print(f'\n--- {name} ---\n{code[:200]}...' if len(code) > 200 else f'\n--- {name} ---\n{code}')
# incomplete_as_dict = list_to_project_dict(incompleteProject)

# my_list = get_difference(incompleteProject, project)
# for d in my_list:
#     print(f"Component {d['name']} is different")
#     print(f"Description: {d['description']}")
#     print("Old Code:")
#     print(d["oldCode"])
#     print("New Code:")
#     print(d["newCode"])
#     print("--------------------------------")
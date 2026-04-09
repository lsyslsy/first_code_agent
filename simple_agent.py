import os
import json
import inspect
from typing import Any

from openai import OpenAI




#  初始化 OpenAI 客户端
api_key = os.getenv("ARK_API_KEY")
client = OpenAI(
    base_url="https://ark-cn-beijing.bytedance.net/api/v3",
    api_key=api_key,
)


def resolve_path(path: str) -> str:
    """
    resolve_path将路径转换为绝对路径
    :param path: 相对路径或者用户路径(~/projects/xx)
    :return: 绝对路径
    """
    # 展开 ~ 符号为用户主目录
    expanded_path = os.path.expanduser(path)
    # 转换为绝对路径
    return os.path.abspath(expanded_path)

def list_files_tool(path:str) -> dict[str, Any]:
    """
    list_files_tool列出目录下的所有文件
    :param path: 目录路径
    :return: 文件列表
    """
    # 需要返回一个字典，包含文件列表，其中每个文件是否是目录或文件

    path = resolve_path(path)
    file_list= []
    for file in os.listdir(path):
        file_list.append({
            "name": file,
            "is_dir": os.path.isdir(os.path.join(path, file))
        })
    
    return {
        "files": file_list,
        "path": path
    }

def read_file_tool(path: str) -> dict[str, Any]:
    """
    read_file_tool从文件里读取内容
    :param path: 文件路径
    :return: 文件内容
    """
    path = resolve_path(path)
    with open(path, "r") as f:
        return {
            "content": f.read()
        }   

def edit_file_tool(path:str, old_str: str, new_str: str) -> dict[str, Any]:
    """
    edit_file_tool编辑文件内容。当path文件不存在时，创建文件写入new_str。否则替换文件中的第一个old_str为new_str。
    :param path: 文件路径
    :param old_str: 旧字符串
    :param new_str: 新字符串
    :return: 编辑结果
    """
    path = resolve_path(path)
    
    # 检查路径是否是目录
    if os.path.exists(path) and os.path.isdir(path):
        return {
            "path": path,
            "success": False,
            "error": "The path is a directory, not a file."
        }

    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(new_str)
            return {
                "path": path,
                "success": True,
                "action": "created"
            }
    else:
        with open(path, "r") as f:
            content = f.read()
        
        if old_str not in content:
            return {
                "path": path,
                "success": False,
                "error": f"Could not find '{old_str}' in the file."
            }
            
        content = content.replace(old_str, new_str, 1)
        with open(path, "w") as f:
            f.write(content)
            return {
                "path": path,
                "success": True,
                "action": "replaced"
            }
    

TOOL_REGISTRY = {
    "read_file": read_file_tool,
    "list_files": list_files_tool,
    "edit_file": edit_file_tool 
}

# get_tool_info 从 TOOL_REGISTRY 中获取工具的信息，包含工具的名称、参数、注释、返回值等
def get_tool_infos() -> dict[str, Any]:
    infos = {}
    for tool in TOOL_REGISTRY:
        info = get_single_tool_info(tool)
        infos[info['name']] = info
    return infos

def get_single_tool_info(tool_name: str) -> dict[str, Any]:
    if tool_name not in TOOL_REGISTRY:
        return {"error": f"Tool '{tool_name}' not found."}
    
    func = TOOL_REGISTRY[tool_name]
    sig = inspect.signature(func)
    
    parameters = {}
    for name, param in sig.parameters.items():
        parameters[name] = {
            "type": str(param.annotation) if param.annotation != inspect.Parameter.empty else "Any",
            "default": param.default if param.default != inspect.Parameter.empty else None,
            "required": param.default == inspect.Parameter.empty
        }
    
    return {
        "name": tool_name,
        "description": inspect.getdoc(func) or "No description provided.",
        "parameters": parameters,
        "return_type": str(sig.return_annotation) if sig.return_annotation != inspect.Signature.empty else "Any"
    }

SystemPrompt = f'''你是一个专业的代码助手，你可以帮助用户解决代码问题。
如果有必要则使用工具解决问题，这里是你可以使用的一些工具列表：
{get_tool_infos()}

''' + '''
如果需要调用工具时，需要输出下面的格式，而且不能包含其他内容
[CALL_FUN]:
{
    "tool": "工具名称",
    "arguments": {
        "参数1": "值1",
        "参数2": "值2",
        ...
    }
}
'''

total_token_usage = 0
def call_llm(user_input: str, messages: list[dict[str, str]]) ->str:
    """
    call_llm调用LLM，返回LLM的回复
    :param user_input: 用户输入
    :return: LLM回复
    """
    print(f"LLM请求: {messages}")  
    response = client.chat.completions.create(
        model="ep-20260107194837-s8nt4",
        messages=messages
    )
    reply =  response.choices[0].message.content
    print(f"LLM回复: {reply}")  
    global total_token_usage
    total_token_usage += response.usage.total_tokens
    print(f"累计消耗token数量: {total_token_usage}")  
    return reply


def run_agent_loop():
    """
    run_agent_loop运行代理循环，从用户侧收到请求，然后不断调用工具，最终返回给用户结果
    """
    messages = [
            {"role": "system", "content": SystemPrompt},
        ]
    while True:
        llm_reply = ''
        user_input = input("用户: ")
        messages.append({"role": "user", "content": user_input})
        llm_reply = call_llm(user_input, messages)
        # 解析llm_reply的值，判断如果是工具调用则，调用工具，把结果返回给LLM
        '''
        [CALL_FUN]:
            {
                "tool": "工具名称",
                "arguments": {
                    "参数1": "值1",
                    "参数2": "值2",
                    ...
                }
            }
        '''

        while True:
            messages.append({"role": "assistant", "content": llm_reply})
            if "[CALL_FUN]" in llm_reply:
                # 调用工具
                # 提取第一个{和最后一个}之间的内容作为请求
                req_str = llm_reply[llm_reply.find("{"):llm_reply.rfind("}")+1]
                req = json.loads(req_str)
                
                tool_name = req["tool"]
                arguments = req["arguments"]
                
                if tool_name == "list_files":
                    list_files_result = list_files_tool(arguments["path"])
                    print(f'call list_files_tool:{list_files_result}')
                    messages.append({"role": "user", "content": f"[TOOL_RESPONSE]: {list_files_result}"})
                
                elif tool_name == "read_file":
                    read_file_result = read_file_tool(arguments["path"])
                    print(f'call read_file_tool:{read_file_result}')
                    messages.append({"role": "user", "content": f"[TOOL_RESPONSE]: {read_file_result}"})
                
                elif tool_name == "edit_file":
                    edit_file_result = edit_file_tool(arguments["path"], arguments["old_str"], arguments["new_str"])
                    print(f'call edit_file_tool:{edit_file_result}')
                    messages.append({"role": "user", "content": f"[TOOL_RESPONSE]: {edit_file_result}"})
                
                else:
                    messages.append({"role": "user", "content": f"Error: Tool '{tool_name}' not found."})
                
                llm_reply = call_llm(user_input, messages)
                messages.append({"role": "assistant", "content": llm_reply})
            else:
               break
           
           
    

if __name__ == "__main__":
    run_agent_loop()
    infos = get_tool_infos()
    print(SystemPrompt)

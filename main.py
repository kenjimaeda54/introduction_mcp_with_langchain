import asyncio
import os

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage
from langchain_mcp_adapters.tools import load_mcp_tools
from langchain_openrouter import ChatOpenRouter
from mcp import StdioServerParameters, stdio_client, ClientSession
from pydantic import SecretStr
from langchain.agents import create_agent


load_dotenv()

APIKEY_OPENROUTER = os.environ.get("OPEN_ROUTER_API_KEY","")

llm = ChatOpenRouter(
     api_key=SecretStr(APIKEY_OPENROUTER),
     model="z-ai/glm-5.3-flash"
)

stdio_server_parameters = StdioServerParameters(
    command="python",
    args=["/Volumes/SSD/documents/introduction_mcp_langchain/server/math_server.py"],
)



async def main():
    # a orderm de read e write é importante, pois o stdio_client espera receber uma tupla (read, write)
    # primerio vem o read, depois o write
    async with stdio_client(stdio_server_parameters) as (read,write):
        async with ClientSession(read_stream=read, write_stream=write) as session:
           await session.initialize()
           #para listar as ferramentas disponíveis
           #tools = await session.list_tools()
           #print(tools)
           tools = await load_mcp_tools(session)
           agent = create_agent(model=llm, tools=tools)
           result = await agent.ainvoke({"messages": [HumanMessage(content="What is the sum of 5 and 7?")]})
           print(result["messages"][-1].content)


if __name__ == "__main__":
    asyncio.run(main())
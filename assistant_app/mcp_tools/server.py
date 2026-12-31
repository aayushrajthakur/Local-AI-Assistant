from mcp.server.fastmcp import FastMCP

from .location import get_current_location
from .image_search import search_images
from .maps import (
    measure_distance_between_places,
    measure_distance_from_current_location,
    search_place,
    show_map,
    show_map_at_current_location,
)
from .news import get_top_news
from .system_info import get_system_info
from .time import get_current_time
from .weather import get_current_weather, get_current_weather_at_current_location


mcp = FastMCP("Local Assistant Read-Only Tools")
mcp.tool()(get_current_time)
mcp.tool()(get_top_news)
mcp.tool()(get_current_weather)
mcp.tool()(get_current_weather_at_current_location)
mcp.tool()(get_system_info)
mcp.tool()(get_current_location)
mcp.tool()(search_images)
mcp.tool()(search_place)
mcp.tool()(show_map)
mcp.tool()(show_map_at_current_location)
mcp.tool()(measure_distance_between_places)
mcp.tool()(measure_distance_from_current_location)


if __name__ == "__main__":
    mcp.run(transport="stdio")

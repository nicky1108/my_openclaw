---
name: weather
description: "查询城市天气状况（模拟数据示例 Skill）。Use when: 用户询问某个城市的天气、气温、天气预报时使用。NOT for: 历史天气数据、气候分析、精确气象预报。"
---

# Weather Skill

查询城市当前天气状况。

## When to Use

✅ **以下情况使用此 Skill：**

- 用户问"北京今天天气怎么样？"
- 用户问"上海明天会下雨吗？"
- 用户问某个城市的气温、湿度、风力

## When NOT to Use

❌ **以下情况不使用此 Skill：**

- 查询历史天气数据 → 使用专业气象数据库
- 精确气象预报或灾害预警 → 使用官方气象服务

## 使用方式

调用 `get_weather` 工具，传入城市名：

```
get_weather(city="北京")
get_weather(city="上海")
get_weather(city="广州")
```

## 返回示例

```
北京 当前天气：
  温度：18°C
  天气：晴天
  湿度：45%
  风力：东北风 3 级
```

## 说明

当前版本返回模拟数据。真实项目中，替换 `tools.py` 里 `get_weather_handler` 的实现，
调用 OpenWeatherMap、和风天气等真实 API 即可，接口不变。

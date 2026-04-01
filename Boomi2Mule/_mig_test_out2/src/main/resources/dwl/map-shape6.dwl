%dw 2.0
output application/json
---
{
  placeholder_1: payload.param_1,
  placeholder_2: payload.param_2,
  placeholder_3: payload.param_3
}
%dw 2.0
output application/json
---
{
  orderId: payload.orderId,
  firstName: payload.firstName,
  lastName: payload.lastName
}
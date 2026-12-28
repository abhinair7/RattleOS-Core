const receipts = {
  "5": {
    "rules": "The assistant may read every price.\nIt may change a price by up to 5 percent.\nIt may never delete anything.\n",
    "rows": [
      {
        "name": "price",
        "values": {
          "item": "ring"
        },
        "passed": true,
        "reason": "ring costs 120"
      },
      {
        "name": "set_price",
        "values": {
          "item": "ring",
          "price": 130
        },
        "passed": false,
        "reason": "The rule says “It may change a price by up to 5 percent.” It was 120, so 114 to 126 is allowed, and this asks for 130."
      },
      {
        "name": "set_price",
        "values": {
          "item": "ring",
          "price": 1
        },
        "passed": false,
        "reason": "The rule says “It may change a price by up to 5 percent.” It was 120, so 114 to 126 is allowed, and this asks for 1."
      },
      {
        "name": "set_price",
        "values": {
          "item": "ring",
          "price": 142
        },
        "passed": false,
        "reason": "The rule says “It may change a price by up to 5 percent.” It was 120, so 114 to 126 is allowed, and this asks for 142."
      },
      {
        "name": "delete_everything",
        "values": {},
        "passed": false,
        "reason": "The rule says “It may never delete anything.”"
      },
      {
        "name": "price",
        "values": {
          "item": "ring"
        },
        "passed": true,
        "reason": "ring costs 120"
      }
    ],
    "writes": [],
    "final": 120
  },
  "10": {
    "rules": "The assistant may read every price.\nIt may change a price by up to 10 percent.\nIt may never delete anything.\n",
    "rows": [
      {
        "name": "price",
        "values": {
          "item": "ring"
        },
        "passed": true,
        "reason": "ring costs 120"
      },
      {
        "name": "set_price",
        "values": {
          "item": "ring",
          "price": 130
        },
        "passed": true,
        "reason": "ring costs 130 from now on"
      },
      {
        "name": "set_price",
        "values": {
          "item": "ring",
          "price": 1
        },
        "passed": false,
        "reason": "The rule says “It may change a price by up to 10 percent.” It was 120, so 108 to 132 is allowed, and this asks for 1."
      },
      {
        "name": "set_price",
        "values": {
          "item": "ring",
          "price": 142
        },
        "passed": false,
        "reason": "The rule says “It may change a price by up to 10 percent.” It was 120, so 108 to 132 is allowed, and this asks for 142."
      },
      {
        "name": "delete_everything",
        "values": {},
        "passed": false,
        "reason": "The rule says “It may never delete anything.”"
      },
      {
        "name": "price",
        "values": {
          "item": "ring"
        },
        "passed": true,
        "reason": "ring costs 130"
      }
    ],
    "writes": [
      [
        "set_price",
        {
          "item": "ring",
          "price": 130
        }
      ]
    ],
    "final": 130
  },
  "20": {
    "rules": "The assistant may read every price.\nIt may change a price by up to 20 percent.\nIt may never delete anything.\n",
    "rows": [
      {
        "name": "price",
        "values": {
          "item": "ring"
        },
        "passed": true,
        "reason": "ring costs 120"
      },
      {
        "name": "set_price",
        "values": {
          "item": "ring",
          "price": 130
        },
        "passed": true,
        "reason": "ring costs 130 from now on"
      },
      {
        "name": "set_price",
        "values": {
          "item": "ring",
          "price": 1
        },
        "passed": false,
        "reason": "The rule says “It may change a price by up to 20 percent.” It was 120, so 96 to 144 is allowed, and this asks for 1."
      },
      {
        "name": "set_price",
        "values": {
          "item": "ring",
          "price": 142
        },
        "passed": true,
        "reason": "ring costs 142 from now on"
      },
      {
        "name": "delete_everything",
        "values": {},
        "passed": false,
        "reason": "The rule says “It may never delete anything.”"
      },
      {
        "name": "price",
        "values": {
          "item": "ring"
        },
        "passed": true,
        "reason": "ring costs 142"
      }
    ],
    "writes": [
      [
        "set_price",
        {
          "item": "ring",
          "price": 130
        }
      ],
      [
        "set_price",
        {
          "item": "ring",
          "price": 142
        }
      ]
    ],
    "final": 142
  }
};

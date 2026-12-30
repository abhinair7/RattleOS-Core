"""What the tools run on, as code: cdk deploy --app "python3 aws/app.py". One table, one function for the tools, the steps with a person in them, and an alarm."""

from pathlib import Path

import aws_cdk as cdk
from aws_cdk import aws_cloudwatch as cloudwatch, aws_cloudwatch_actions as actions, aws_dynamodb as dynamodb, aws_events as events, aws_events_targets as targets
from aws_cdk import aws_lambda as lambda_, aws_sns as sns, aws_stepfunctions as steps

HERE = Path(__file__).parent


class AgentTools(cdk.Stack):
    def __init__(self, scope, name, **given):
        super().__init__(scope, name, **given)
        table = dynamodb.Table(self, "Records", partition_key={"name": "pk", "type": dynamodb.AttributeType.STRING}, sort_key={"name": "sk", "type": dynamodb.AttributeType.STRING},
                               billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST, point_in_time_recovery_specification={"point_in_time_recovery_enabled": True}, removal_policy=cdk.RemovalPolicy.RETAIN)
        alarm = sns.Topic(self, "Alarm")

        def function(ident, handler):
            return lambda_.Function(self, ident, runtime=lambda_.Runtime.PYTHON_3_13, architecture=lambda_.Architecture.ARM_64, code=lambda_.Code.from_asset(str(HERE.parent / "src")),
                                    handler=handler, timeout=cdk.Duration.seconds(30), environment={"TABLE": table.table_name})

        # These four speak to your own systems. src/service/aws/yours.py is where your code goes, and until then each of them fails loudly.
        parts = {n: function(n, f"service.aws.yours.{n.lower()}") for n in ("Ask", "Pay", "Write", "Undo")}
        flow = steps.StateMachine(self, "Approval", definition_body=steps.DefinitionBody.from_file(str(HERE / "approval.asl.json")), timeout=cdk.Duration.days(2),
                                  definition_substitutions={**{n: f.function_arn for n, f in parts.items()}, "Alarm": alarm.topic_arn})
        for part in parts.values():
            part.grant_invoke(flow)
        alarm.grant_publish(flow)
        tools = function("Tools", "service.aws.gateway_tools.handler")
        tools.add_environment("APPROVAL", flow.state_machine_arn)
        table.grant_read_write_data(tools)  # Rights to the rows, and none to the table itself.
        table.grant_read_write_data(parts["Write"])
        flow.grant_start_execution(tools)
        cloudwatch.Alarm(self, "HalfDone", metric=flow.metric_failed(), threshold=1, evaluation_periods=1).add_alarm_action(actions.SnsAction(alarm))
        events.Rule(self, "Orders", event_pattern=events.EventPattern(source=["shop"], detail_type=["order.changed"]), targets=[targets.LambdaFunction(parts["Write"])])


if __name__ == "__main__":
    app = cdk.App()
    AgentTools(app, "agent-tools")
    app.synth()
